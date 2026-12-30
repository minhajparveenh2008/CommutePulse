from dataclasses import dataclass
from app.core.config import get_settings


@dataclass
class SimulatorState:
    scenario: str = "normal"  # normal | heavy_rain | chepauk_cricket | service_delay
    load_guard_max_occupancy_pct: float = 65.0

    def to_dict(self) -> dict:
        return {
            "scenario": self.scenario,
            "is_simulated": self.scenario != "normal",
            "load_guard_max_occupancy_pct": self.load_guard_max_occupancy_pct,
            "label": {
                "normal": "Normal Live Conditions",
                "heavy_rain": "SIMULATED: Heavy Rainfall",
                "chepauk_cricket": "SIMULATED: Chepauk Cricket Event",
                "service_delay": "SIMULATED: Unexpected Service Delay",
            }.get(self.scenario, "Normal Live Conditions"),
        }


_settings = get_settings()
simulation_state = SimulatorState(
    scenario="normal",
    load_guard_max_occupancy_pct=_settings.load_guard_max_occupancy_pct,
)
