"""Independent paired A/B comparative Eclipse SUMO + TraCI benchmark runner.

Runs two completely independent headless SUMO simulations for every seed:
  - Scenario A (NORMAL_TRAFFIC): baseline signal cycles, preemption OFF, alerts OFF.
  - Scenario B (GREEN_CORRIDOR): identical network, O/D, demand, and seed,
    8-state safety preemption ON, simulated nearby-driver alerts ON.

All metrics come strictly from actual Eclipse SUMO + TraCI output. No results
are fabricated or hardcoded.
"""

from __future__ import annotations

import csv
import io
import logging
import math
import statistics
import time
from datetime import datetime, timezone
from typing import Dict, List, Set, Tuple

from backend.app.core.config import Settings
from backend.app.models.simulation import (
    ComparisonReport,
    ComparisonRequest,
    ComparisonSummaryStats,
    EmergencyIncident,
    JunctionPerfMetrics,
    PairedSeedComparison,
    PerJunctionComparison,
    ScenarioRunMetrics,
    TrafficGenerationConfig,
)
from backend.app.routing.corridor_router import CorridorRouter
from backend.app.simulation.emergency_planner import (
    DynamicEmergencyPlanner,
    write_dynamic_bengaluru_scenario,
)
from backend.app.simulation.network_loader import ParsedNetwork
from backend.app.simulation.preemption import GreenCorridorPreemptionController
from backend.app.simulation.traffic_generator import generate_runtime_scenario

logger = logging.getLogger(__name__)


def _mean_std(vals: List[float]) -> Tuple[float, float]:
    if not vals:
        return 0.0, 0.0
    m = statistics.mean(vals)
    s = statistics.stdev(vals) if len(vals) >= 2 else 0.0
    return round(m, 2), round(s, 2)


def _run_single_sumo_trial(
    settings: Settings,
    network: ParsedNetwork,
    config_file_str: str,
    seed: int,
    max_sim_sec: float,
    ambulance_id: str,
    preemption_enabled: bool,
    driver_alerts_enabled: bool,
    label_prefix: str,
    tracked_tls_ids: List[str] | None = None,
) -> ScenarioRunMetrics:
    """Execute one independent headless Eclipse SUMO + TraCI run and collect metrics."""
    sumo_binary = settings.resolve_sumo_binary()
    if not sumo_binary:
        raise RuntimeError(
            "Eclipse SUMO executable not found. Install SUMO and set SUMO_HOME in .env."
        )

    settings.ensure_sumo_tools_on_path()
    import traci

    is_corridor_edge = lambda eid: bool(network.edges.get(eid) and network.edges[eid].is_corridor)
    if tracked_tls_ids is not None:
        ordered_tls = [
            network.traffic_lights[tid] for tid in tracked_tls_ids if tid in network.traffic_lights
        ]
    else:
        ordered_tls = sorted(network.traffic_lights.values(), key=lambda t: t.order)
    tls_ids = [t.id for t in ordered_tls]

    preemption = GreenCorridorPreemptionController(
        lookahead_meters=settings.preemption_lookahead_meters,
        min_green_sec=settings.preemption_min_green_sec,
        yellow_interval_sec=settings.preemption_yellow_interval_sec,
        all_red_clearance_sec=settings.preemption_all_red_clearance_sec,
        pedestrian_clearance_sec=settings.preemption_pedestrian_clearance_sec,
        emergency_green_duration_sec=settings.preemption_emergency_green_duration_sec,
        max_priority_duration_sec=settings.preemption_max_priority_duration_sec,
        hold_buffer_sec=settings.preemption_hold_buffer_sec,
        clearance_distance_m=settings.preemption_clearance_distance_m,
        enabled=preemption_enabled,
    )

    cmd = [
        sumo_binary,
        "-c",
        config_file_str,
        "--step-length",
        "1.0",
        "--seed",
        str(seed),
        "--start",
        "--quit-on-end",
        "--no-warnings",
        "true",
    ]
    conn_label = f"cmp_{label_prefix}_{seed}_{int(time.time() * 1000000)}"
    traci.start(cmd, label=conn_label)
    conn = traci.getConnection(conn_label)

    # Metrics accumulators
    depart_time: float | None = None
    arrive_time: float | None = None
    total_waiting_sec = 0.0
    complete_stops = 0
    was_stopped = False
    speed_samples: List[float] = []
    alerted_vehicles: Set[str] = set()
    sim_alert_count = 0

    junc_wait: Dict[str, float] = {tid: 0.0 for tid in tls_ids}
    junc_stops: Dict[str, int] = {tid: 0 for tid in tls_ids}
    junc_was_stopped: Dict[str, bool] = {tid: False for tid in tls_ids}
    junc_speeds: Dict[str, List[float]] = {tid: [] for tid in tls_ids}
    junc_preempted: Set[str] = set()

    try:
        preemption.initialize(conn, 0.0)
        sim_t = 0.0

        while sim_t < max_sim_sec:
            conn.simulationStep()
            sim_t = float(conn.simulation.getTime())

            veh_ids = set(conn.vehicle.getIDList())
            amb_active = ambulance_id in veh_ids

            if amb_active:
                if depart_time is None:
                    depart_time = sim_t

                preemption.step(conn, sim_t, [ambulance_id], is_corridor_edge)

                spd_mps = float(conn.vehicle.getSpeed(ambulance_id))
                spd_kmh = spd_mps * 3.6
                speed_samples.append(spd_kmh)

                is_stopped = spd_mps < 0.5
                if is_stopped:
                    total_waiting_sec += 1.0
                    if not was_stopped:
                        complete_stops += 1
                        was_stopped = True
                else:
                    was_stopped = False

                # Attribute delay/stops/speed to the nearest upcoming signalized junction
                upcoming = conn.vehicle.getNextTLS(ambulance_id)
                if upcoming:
                    near_tls, _idx, near_dist, _st = upcoming[0]
                    if near_tls in junc_wait and float(near_dist) <= 300.0:
                        junc_speeds[near_tls].append(spd_kmh)
                        if is_stopped:
                            junc_wait[near_tls] += 1.0
                            if not junc_was_stopped[near_tls]:
                                junc_stops[near_tls] += 1
                                junc_was_stopped[near_tls] = True
                        else:
                            junc_was_stopped[near_tls] = False

                # Simulated nearby-driver alerts (strictly in-memory count, no SMS/WhatsApp)
                if driver_alerts_enabled:
                    ax, ay = conn.vehicle.getPosition(ambulance_id)
                    for vid in veh_ids:
                        if vid == ambulance_id or vid in alerted_vehicles:
                            continue
                        vx, vy = conn.vehicle.getPosition(vid)
                        if math.hypot(vx - ax, vy - ay) <= settings.driver_alert_radius_meters:
                            alerted_vehicles.add(vid)
                            sim_alert_count += 1
            else:
                # Let preemption finish restoring gracefully after ambulance arrives
                preemption.step(conn, sim_t, [], is_corridor_edge)
                if depart_time is not None and arrive_time is None:
                    arrive_time = sim_t
                    break

        for rec in preemption.get_all_logs():
            if rec.green_activation_time_sec is not None:
                junc_preempted.add(rec.junction_id)

    finally:
        try:
            conn.close(wait=False)
        except Exception:
            pass

    arrived = arrive_time is not None
    if depart_time is None:
        travel_time = 0.0
    else:
        end_t = arrive_time if arrive_time is not None else max_sim_sec
        travel_time = max(0.0, end_t - depart_time)

    per_junc_items: List[JunctionPerfMetrics] = []
    for tl in ordered_tls:
        spds = junc_speeds[tl.id]
        per_junc_items.append(
            JunctionPerfMetrics(
                junction_id=tl.id,
                junction_name=tl.name,
                waiting_time_sec=round(junc_wait[tl.id], 2),
                stops=junc_stops[tl.id],
                avg_speed_kmh=round(sum(spds) / len(spds), 1) if spds else 0.0,
                preempted=(tl.id in junc_preempted),
            )
        )

    avg_junc_delay = (
        round(sum(junc_wait.values()) / len(ordered_tls), 2) if ordered_tls else 0.0
    )

    return ScenarioRunMetrics(
        scenario_label="GREEN_CORRIDOR" if preemption_enabled else "NORMAL_TRAFFIC",
        seed=seed,
        preemption_enabled=preemption_enabled,
        driver_alerts_enabled=driver_alerts_enabled,
        ambulance_arrived=arrived,
        total_travel_time_sec=round(travel_time, 2),
        total_waiting_time_sec=round(total_waiting_sec, 2),
        complete_stops=complete_stops,
        avg_junction_delay_sec=avg_junc_delay,
        avg_speed_kmh=round(sum(speed_samples) / len(speed_samples), 1) if speed_samples else 0.0,
        preemption_activations=preemption.total_activations,
        simulated_driver_alerts=sim_alert_count,
        per_junction=per_junc_items,
    )


def run_paired_comparison(
    settings: Settings,
    network: ParsedNetwork,
    router: CorridorRouter,
    req: ComparisonRequest,
    emergency_planner: DynamicEmergencyPlanner | None = None,
    active_emergency: EmergencyIncident | None = None,
) -> ComparisonReport:
    """Run independent Normal vs Green Corridor SUMO pairs across all requested seeds."""
    paired_runs: List[PairedSeedComparison] = []
    total_vehs_last = 0
    tracked_tls_ids: List[str] | None = (
        [s.id for s in active_emergency.route_signals]
        if (emergency_planner is not None and active_emergency is not None and active_emergency.route_signals)
        else None
    )

    for seed in req.seeds:
        traffic_cfg = TrafficGenerationConfig(
            density=req.density,
            density_multiplier=req.density_multiplier,
            begin_time_sec=0.0,
            end_time_sec=req.duration_sec,
            speed_multiplier=req.speed_multiplier,
            passenger_share=req.passenger_share,
            bus_share=req.bus_share,
            truck_share=req.truck_share,
            random_seed=seed,
            ambulance_origin=req.ambulance_origin,
            ambulance_destination=req.ambulance_destination,
            ambulance_depart_sec=req.ambulance_depart_sec,
        )
        if emergency_planner is not None and active_emergency is not None:
            # Comparison seeds vary background traffic independently from the emergency seed
            amb_id = active_emergency.dispatched_ambulance_id
            gen_dyn = write_dynamic_bengaluru_scenario(
                network=network,
                planner=emergency_planner,
                incident=active_emergency,
                simulation_dir=settings.simulation_path,
                traffic_cfg=traffic_cfg,
                ambulance_id=amb_id,
                step_length=1.0,
                sequential_legs=False,  # continuous Depot->Accident->Hospital for headless timing comparison
            )
            cfg_file_str = str(gen_dyn.config_file)
            total_vehs_last = gen_dyn.total_vehicles
        else:
            amb_id = "AMB-01"
            gen = generate_runtime_scenario(
                network=network,
                router=router,
                simulation_dir=settings.simulation_path,
                cfg=traffic_cfg,
                ambulance_id=amb_id,
                step_length=1.0,
            )
            cfg_file_str = str(gen.config_file)
            total_vehs_last = gen.total_vehicles

        # Independent Scenario A: NORMAL TRAFFIC (no preemption, no driver alerts)
        normal = _run_single_sumo_trial(
            settings=settings,
            network=network,
            config_file_str=cfg_file_str,
            seed=seed,
            max_sim_sec=req.duration_sec,
            ambulance_id=amb_id,
            preemption_enabled=False,
            driver_alerts_enabled=False,
            label_prefix="norm",
            tracked_tls_ids=tracked_tls_ids,
        )

        # Independent Scenario B: GREEN CORRIDOR (exact same network, O/D, demand, seed)
        green = _run_single_sumo_trial(
            settings=settings,
            network=network,
            config_file_str=cfg_file_str,
            seed=seed,
            max_sim_sec=req.duration_sec,
            ambulance_id=amb_id,
            preemption_enabled=True,
            driver_alerts_enabled=True,
            label_prefix="green",
            tracked_tls_ids=tracked_tls_ids,
        )

        wait_saved = round(normal.total_waiting_time_sec - green.total_waiting_time_sec, 2)
        travel_saved = round(normal.total_travel_time_sec - green.total_travel_time_sec, 2)
        reduction_pct = (
            round(
                ((normal.total_travel_time_sec - green.total_travel_time_sec)
                 / normal.total_travel_time_sec)
                * 100.0,
                2,
            )
            if normal.total_travel_time_sec > 0
            else 0.0
        )

        paired_runs.append(
            PairedSeedComparison(
                seed=seed,
                normal=normal,
                green_corridor=green,
                waiting_time_saved_sec=wait_saved,
                travel_time_saved_sec=travel_saved,
                travel_time_reduction_pct=reduction_pct,
                stops_saved=normal.complete_stops - green.complete_stops,
            )
        )

    # Multi-seed statistical summary (mean and sample standard deviation)
    n_tt_m, n_tt_s = _mean_std([p.normal.total_travel_time_sec for p in paired_runs])
    g_tt_m, g_tt_s = _mean_std([p.green_corridor.total_travel_time_sec for p in paired_runs])
    ts_m, ts_s = _mean_std([p.travel_time_saved_sec for p in paired_runs])
    rp_m, rp_s = _mean_std([p.travel_time_reduction_pct for p in paired_runs])
    n_w_m, _ = _mean_std([p.normal.total_waiting_time_sec for p in paired_runs])
    g_w_m, _ = _mean_std([p.green_corridor.total_waiting_time_sec for p in paired_runs])
    ws_m, ws_s = _mean_std([p.waiting_time_saved_sec for p in paired_runs])
    n_st_m, _ = _mean_std([float(p.normal.complete_stops) for p in paired_runs])
    g_st_m, _ = _mean_std([float(p.green_corridor.complete_stops) for p in paired_runs])
    ss_m, _ = _mean_std([float(p.stops_saved) for p in paired_runs])
    n_jd_m, _ = _mean_std([p.normal.avg_junction_delay_sec for p in paired_runs])
    g_jd_m, _ = _mean_std([p.green_corridor.avg_junction_delay_sec for p in paired_runs])

    summary = ComparisonSummaryStats(
        num_seeds=len(paired_runs),
        mean_normal_travel_time_sec=n_tt_m,
        std_normal_travel_time_sec=n_tt_s,
        mean_green_travel_time_sec=g_tt_m,
        std_green_travel_time_sec=g_tt_s,
        mean_travel_time_saved_sec=ts_m,
        std_travel_time_saved_sec=ts_s,
        mean_travel_time_reduction_pct=rp_m,
        std_travel_time_reduction_pct=rp_s,
        mean_normal_waiting_time_sec=n_w_m,
        mean_green_waiting_time_sec=g_w_m,
        mean_waiting_time_saved_sec=ws_m,
        std_waiting_time_saved_sec=ws_s,
        mean_normal_stops=n_st_m,
        mean_green_stops=g_st_m,
        mean_stops_saved=ss_m,
        mean_normal_avg_junction_delay_sec=n_jd_m,
        mean_green_avg_junction_delay_sec=g_jd_m,
    )

    # Aggregate per-junction metrics across all seeds
    if tracked_tls_ids is not None:
        ordered_tls = [
            network.traffic_lights[tid] for tid in tracked_tls_ids if tid in network.traffic_lights
        ]
    else:
        ordered_tls = sorted(network.traffic_lights.values(), key=lambda t: t.order)
    per_junction: List[PerJunctionComparison] = []
    for tl in ordered_tls:
        n_items = [
            next(j for j in p.normal.per_junction if j.junction_id == tl.id)
            for p in paired_runs
        ]
        g_items = [
            next(j for j in p.green_corridor.per_junction if j.junction_id == tl.id)
            for p in paired_runs
        ]
        nw = statistics.mean([i.waiting_time_sec for i in n_items])
        gw = statistics.mean([i.waiting_time_sec for i in g_items])
        per_junction.append(
            PerJunctionComparison(
                junction_id=tl.id,
                junction_name=tl.name,
                normal_avg_wait_sec=round(nw, 2),
                green_avg_wait_sec=round(gw, 2),
                wait_saved_sec=round(nw - gw, 2),
                normal_avg_stops=round(statistics.mean([i.stops for i in n_items]), 2),
                green_avg_stops=round(statistics.mean([i.stops for i in g_items]), 2),
                normal_avg_speed_kmh=round(statistics.mean([i.avg_speed_kmh for i in n_items]), 1),
                green_avg_speed_kmh=round(statistics.mean([i.avg_speed_kmh for i in g_items]), 1),
                preempted_runs=sum(1 for i in g_items if i.preempted),
            )
        )

    replay_cfg = TrafficGenerationConfig(
        density=req.density,
        density_multiplier=req.density_multiplier,
        begin_time_sec=0.0,
        end_time_sec=req.duration_sec,
        speed_multiplier=req.speed_multiplier,
        passenger_share=req.passenger_share,
        bus_share=req.bus_share,
        truck_share=req.truck_share,
        random_seed=req.seeds[0],
        ambulance_origin=req.ambulance_origin,
        ambulance_destination=req.ambulance_destination,
        ambulance_depart_sec=req.ambulance_depart_sec,
    )

    return ComparisonReport(
        generated_at_iso=datetime.now(timezone.utc).isoformat(),
        parameters=req,
        total_vehicles_per_run=total_vehs_last,
        replay_traffic_config=replay_cfg,
        paired_runs=paired_runs,
        summary=summary,
        per_junction=per_junction,
    )


def report_to_csv(report: ComparisonReport) -> str:
    """Serialize a ComparisonReport into clean tabular CSV for download."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["note", report.disclaimer])
    writer.writerow(["generated_at", report.generated_at_iso])
    writer.writerow(["formula", report.formula])
    writer.writerow([])
    writer.writerow(
        [
            "seed",
            "normal_travel_time_s",
            "green_travel_time_s",
            "travel_time_saved_s",
            "travel_time_reduction_pct",
            "normal_waiting_time_s",
            "green_waiting_time_s",
            "waiting_time_saved_s",
            "normal_stops",
            "green_stops",
            "stops_saved",
            "normal_avg_junc_delay_s",
            "green_avg_junc_delay_s",
            "green_preemptions",
            "green_simulated_alerts",
        ]
    )
    for p in report.paired_runs:
        writer.writerow(
            [
                p.seed,
                p.normal.total_travel_time_sec,
                p.green_corridor.total_travel_time_sec,
                p.travel_time_saved_sec,
                p.travel_time_reduction_pct,
                p.normal.total_waiting_time_sec,
                p.green_corridor.total_waiting_time_sec,
                p.waiting_time_saved_sec,
                p.normal.complete_stops,
                p.green_corridor.complete_stops,
                p.stops_saved,
                p.normal.avg_junction_delay_sec,
                p.green_corridor.avg_junction_delay_sec,
                p.green_corridor.preemption_activations,
                p.green_corridor.simulated_driver_alerts,
            ]
        )

    writer.writerow([])
    writer.writerow(
        [
            "junction_id",
            "junction_name",
            "normal_avg_wait_s",
            "green_avg_wait_s",
            "wait_saved_s",
            "normal_avg_stops",
            "green_avg_stops",
            "normal_avg_speed_kmh",
            "green_avg_speed_kmh",
            "preempted_runs",
        ]
    )
    for j in report.per_junction:
        writer.writerow(
            [
                j.junction_id,
                j.junction_name,
                j.normal_avg_wait_sec,
                j.green_avg_wait_sec,
                j.wait_saved_sec,
                j.normal_avg_stops,
                j.green_avg_stops,
                j.normal_avg_speed_kmh,
                j.green_avg_speed_kmh,
                j.preempted_runs,
            ]
        )
    return buf.getvalue()
