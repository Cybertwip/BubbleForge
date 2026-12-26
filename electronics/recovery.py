"""Post-rectifier budgets for the pooled rectifier or legacy separate banks.

The average-power cold-start screen follows TI SLUSBH2G, sections 6.5,
7.4.2 and 8.1.1. It does not establish the clamped current waveform,
a start guarantee, or a verified PMIC design.
"""
from math import isclose, isfinite

CIN_F = 4.7e-6
COUT_F = 4.7e-6
START_V = .7        # upper end of the 0.6–0.7 V cold-start range
START_W = 15e-6     # screening point under datasheet test conditions
START_EFF = .05     # conservative estimate in TI's startup calculation


def bank_startup(bank, *, managers=1):
    """Charge each CIN and local STORE before enabling its buffer output.

    Assume a constant DC equivalent at the PMIC input, isolated outputs, and no idle
    droop while startup proceeds. Reserve the entire input cost, including
    the energy trapped in bank capacitors. None is useful output at C1.
    """
    params = bank['component_assumptions']
    vin = params['harvester_dc_voltage_assumed_v']
    vstore = params['pmic_storage_v_assumed']
    available = bank['receiver_rectified_W'] - bank['frontend_esr_loss_W']
    if not (isfinite(available) and available >= 0 and 2 <= vstore <= 5.5):
        raise ValueError('Invalid bank power or storage rail')
    eligible = START_W <= available <= .4 and max(
        params['pmic_cold_start_threshold_v'], START_V) <= vin < vstore
    reserve = .5 * CIN_F * vin**2 + .5 * COUT_F * vstore**2 / START_EFF
    return {
        'screen_passed': eligible,
        'hardware_verified': False,
        'pmic_count': managers,
        'input_after_esr_W_pooled': available*managers,
        'minimum_input_W_pooled': START_W*managers,
        'minimum_voltage_V': START_V,
        'input_voltage_V_assumed': vin,
        'reserve_J_per_pmic': reserve,
        'total_reserve_J': reserve * managers,
        'input_cap_F': CIN_F,
        'storage_cap_F': COUT_F,
        'startup_efficiency_assumed': START_EFF,
        'delay_s': reserve / available if eligible else None,
        'buffer_hold_V': vstore,
    }


def event_budget(bubble):
    """Disjoint event sinks and two rectifier outputs. Keep ODE error signed."""
    b = bubble
    thermal = b['plasma_thermalized_j']
    wave = b['incident_wave_energy_j']
    work = b['total_wall_work_j']
    # Signed pressure work can be negative when expansion drives the field.
    # Field energy leaving the model receives no second collection credit.
    sinks = {
        'wave_drive_and_transport': b['pulse_source_energy_j'] - b['plasma_source_j'] - wave,
        'unabsorbed_field': wave - work,
        'plasma_escape_and_nonthermal': b['plasma_source_j'] - thermal,
        'cooling': b['plasma_cooling_j'],
        'viscosity': b['viscous_dissipation_j'],
        'uncollected_sound': b['acoustic_emission_j'] - b['acoustic_receiver_rectified_j'],
        'wall_conversion': b['wall_work_extracted_j'] - b['wall_receiver_rectified_j'],
        'uncredited_final_state': b['plasma_internal_remaining_j'] + b['remaining_mechanical_delta_j'],
    }
    raw = b['receiver_rectified_j']
    residual = b['energy_residual_j']
    if (not all(isfinite(v) and v >= -1e-16 for v in sinks.values())
            or not isclose(sum(sinks.values()) + raw + residual, b['pulse_source_energy_j'],
                           rel_tol=1e-10, abs_tol=1e-16)):
        raise ValueError('Unfunded or inconsistent event energy')
    return {'input_J': b['pulse_source_energy_j'], 'sinks_J': sinks,
            'rectified_J': raw, 'ode_residual_J': residual}
