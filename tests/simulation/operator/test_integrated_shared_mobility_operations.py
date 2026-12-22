"""Unit tests for the integrated shared mobility operations."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import Mock

import pandas as pd
import pytest
import simpy

from simulation.helper.configuration.configuration import (
    IntegratedSharedMobilityOperationsConfig,
)
from simulation.helper.enums import VehicleType
from simulation.operator.mixed_shared_vehicle_fleet import MixedSharedVehicleFleet
from simulation.operator.operations_management.integrated_shared_mobility_operations import (
    IntegratedSharedMobilityOperations,
)
from simulation.operator.operations_management.operations import OperationsDependencies

pytestmark = pytest.mark.unit

BIKE = VehicleType.BIKE


class FleetStub(MixedSharedVehicleFleet):
    """Fleet of 50 bikes, known only by their count."""

    def __init__(self) -> None:
        pass

    @property
    def count_by_type(self) -> dict[VehicleType, int]:
        return {BIKE: 50}


def _operations(
    offsets_m: dict[str, int], base_regions: list[str], service_workers: int = 10
) -> IntegratedSharedMobilityOperations:
    """Build operations for bikes in regions on a straight line."""
    sim = Mock()
    sim.env = simpy.Environment()
    sim.uid_manager.generate_uid.return_value = (1, "uid")
    return IntegratedSharedMobilityOperations(
        OperationsDependencies(
            sim=sim,
            operator=SimpleNamespace(fleet=FleetStub(), ledger=Mock()),
            world=Mock(),
            operations_config=IntegratedSharedMobilityOperationsConfig(
                OPERATIONS_START=0,
                OPERATIONS_DURATION=60,
                TIME_BETWEEN_OPERATIONS=1440,
                RECHARGE_THRESHOLD=0.4,
                NUMBER_OF_SERVICE_WORKERS=service_workers,
                CHARGING_STATION_POWER=50.0,
                BASE_REGIONS=base_regions,
            ),
            distance_matrix=pd.DataFrame(
                {
                    a: {b: abs(x_a - x_b) for b, x_b in offsets_m.items()}
                    for a, x_a in offsets_m.items()
                }
            ),
        )
    )


def _fleet_state(residual_supply: dict[str, int]) -> pd.DataFrame:
    """Build a fleet state in which every excess bike can leave its region."""
    vehicle_buffer = 3
    return pd.DataFrame(
        {
            "hex_id": list(residual_supply),
            f"Residual_Supply_{BIKE}": list(residual_supply.values()),
            f"{BIKE}": [
                max(residual, 0) + vehicle_buffer
                for residual in residual_supply.values()
            ],
        }
    )


@pytest.mark.parametrize(
    ("excess", "service_workers", "expected"),
    [
        pytest.param(
            {"A": 5, "B": 6, "C": 4},
            10,
            [[("A", 5), ("B", 3)], [("B", 3), ("C", 4)]],
            id="remainder_joins_next_pool",
        ),
        pytest.param(
            {"A": 4, "B": 4, "C": 5},
            10,
            [[("A", 4), ("B", 4)], [("C", 5)]],
            id="region_after_full_pool_starts_next_pool",
        ),
        pytest.param(
            {"A": 5, "B": 6, "C": 4},
            1,
            [[("A", 5), ("B", 3)]],
            id="stops_without_service_workers",
        ),
        pytest.param(
            {"A": 5, "B": 14},
            10,
            [[("B", 8)], [("A", 5), ("B", 3)], [("B", 3)]],
            id="full_load_goes_alone",
        ),
    ],
)
def test_relocation_pools_carry_remaining_vehicles(
    excess: dict[str, int], service_workers: int, expected: list[list[tuple[str, int]]]
) -> None:
    # One service worker carries 8 bikes
    operations = _operations(
        {"T": 0, "A": 100, "B": 200, "C": 300}, ["T"], service_workers
    )

    plan = operations.identify_potential_relocations(
        _fleet_state({"T": -sum(excess.values()), **excess})
    )

    assert [
        [(origin, vehicles) for origin, _, vehicles, _ in job] for job in plan[BIKE]
    ] == expected


def test_pooled_relocation_distance_leaves_out_longer_edge_at_destination() -> None:
    # The round trip T-A-B-T is 400 m, without B-T it is 200 m for two pick-ups
    operations = _operations({"T": 0, "A": 100, "B": 200}, ["T"])

    plan = operations.identify_potential_relocations(
        _fleet_state({"T": -8, "A": 4, "B": 4})
    )

    assert plan[BIKE] == [[("A", "T", 4, 100), ("B", "T", 4, 100)]]


def test_charging_plan_picks_nearest_fleet_base() -> None:
    operations = _operations({"R": 0, "far": 900, "near": 100}, ["far", "near"])
    state = pd.DataFrame({"hex_id": ["R"], f"{BIKE}_Low_SoC": [8]})

    plan = operations.calculate_charging_plan(state)

    assert plan[BIKE] == [[("R", "near", 8, 100)]]
