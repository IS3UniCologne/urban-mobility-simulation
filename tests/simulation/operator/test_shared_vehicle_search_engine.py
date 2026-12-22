"""Unit tests for the shared vehicle search engine."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from simulation.helper.enums import VehicleType
from simulation.operator.search_engine import SearchEngineDependencies
from simulation.operator.shared_vehicle_search_engine import SharedVehicleSearchEngine
from simulation.vehicle.shared_vehicle import SharedVehicle

pytestmark = pytest.mark.unit


class PositionStub:
    """Position on a straight line."""

    def __init__(self, offset_m: float) -> None:
        self.offset_m = offset_m

    def __lshift__(self, other: PositionStub) -> float:
        return abs(self.offset_m - other.offset_m)


class SharedVehicleStub(SharedVehicle):
    """Parked vehicle that rides 500 m per minute, up to its range."""

    def __init__(self, uid: str, offset_m: float, range_m: float) -> None:
        self._stub_uid = uid
        self._stub_position = PositionStub(offset_m)
        self._range_m = range_m

    @property
    def uid(self) -> str:
        return self._stub_uid

    @property
    def position(self) -> PositionStub:
        return self._stub_position

    @property
    def energy_system(self) -> SimpleNamespace:
        return SimpleNamespace(
            has_enough_energy=lambda distance: distance <= self._range_m
        )

    @property
    def convenience(self) -> int:
        return 1

    @property
    def price_per_minute(self) -> float:
        return 0.2

    @property
    def price_per_trip(self) -> float:
        return 1.0

    def calculate_travel_time(self, distance: float) -> float:
        return distance / 500


def test_route_starts_at_each_vehicle() -> None:
    ahead = SharedVehicleStub("ahead", offset_m=300, range_m=5700)
    behind = SharedVehicleStub("behind", offset_m=-300, range_m=6300)
    out_of_range = SharedVehicleStub("out_of_range", offset_m=-300, range_m=6000)
    fleet = SimpleNamespace(
        config=SimpleNamespace(
            VEHICLES=[
                SimpleNamespace(VEHICLE_TYPE=VehicleType.BIKE, WALKING_DISTANCE=500)
            ]
        ),
        parking_vehicles_in_radius=lambda origin, radius: [ahead, behind, out_of_range],
    )
    engine = SharedVehicleSearchEngine(
        SearchEngineDependencies(
            sim=Mock(), config=Mock(), operator=SimpleNamespace(fleet=fleet)
        )
    )
    request = SimpleNamespace(origin=PositionStub(0), destination=PositionStub(6000))

    alternatives = engine.search_for_transportation_alternatives(
        request
    ).transportation_alternatives

    assert [a.vehicle for a in alternatives] == [ahead, behind]
    assert [a.route.origin for a in alternatives] == [ahead.position, behind.position]
    assert [a.distance for a in alternatives] == [5700, 6300]
    assert [a.duration for a in alternatives] == pytest.approx([11.4, 12.6])
    assert [a.price for a in alternatives] == pytest.approx([3.28, 3.52])
