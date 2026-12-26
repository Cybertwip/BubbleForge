"""Independent, source-funded microbubble array screening for the live model.

A cell has its own acoustic boundary and wall receiver. Identical cells may
be phase staggered, but cannot share a single incident energy budget. The
Bond number screens gravity versus surface tension; it contributes no power.
The grouped PMIC architecture and acoustic isolation are unverified.
"""
from dataclasses import asdict, dataclass, replace
from functools import lru_cache
from math import isfinite, sqrt
from itertools import product

from physics.expansion import gravity_scales, storage
from physics.forced_compression import CompressionCase
from electronics.recovery import bank_startup, event_budget
from electronics.distribution import FEEDER, PREVIOUS_PATH_OHM, PREVIOUS_MONITOR_W

from electronics.microsystem import DEFAULT_MICROSYSTEM
from live_runtime import (DESIGN_CIRCUIT, DESIGN_COMPRESSION, LiveSession,
                          MIN_REQUIRED_CONTRACTION_PCT, validate_operating_point)

RECOVERY_TARGET_PCT = 0.01
NET_LOSS_TARGET_PCT = 0.01
CELLS_PER_BANK = 32
MAX_BANKS = 128
# Model a genuinely useful auxiliary load with finite demand when storage fills.
# Charge and delivery share the assumed 85% regulated conversion budget.
AUXILIARY_LOAD_DEMAND_W = .010
POWER_PATH_CONTROL_W = 10e-6
EXPANDO_COMPRESSION = replace(DESIGN_COMPRESSION, pulse_energy_j=.5e-6,
                             active_wave_source_j=.05e-6, plasma_source_j=1.1e-6,
                             wall_impedance_pa_s_m=1400.)


# Native DC-feed study: the load must accept an already compatible source
# voltage. Upstream source production/regulation is outside the DC-terminal
# boundary and must be separately qualified. Resistance and bias are design
# assumptions, not measured part performance or efficiency fitting.
@dataclass(frozen=True)
class DirectFeed:
    vin_V: float = 42.72
    power_target_W: float = 72.
    frequency_Hz: float = 0.
    path_resistance_ohm: float = PREVIOUS_PATH_OHM
    protection_monitor_W: float = PREVIOUS_MONITOR_W

    def electrical(self):
        if (any(not isfinite(x) or x < 0 for x in asdict(self).values())
                or self.power_target_W == 0 or self.vin_V == 0
                or self.vin_V**2 <= 4*self.path_resistance_ohm*self.power_target_W):
            raise ValueError("No stable positive DC operating point")
        # Solve Vout = Vin - I*R, Pout = Vout*I. All series dissipation
        # and independent monitoring power are debited at the input.
        current = 2*self.power_target_W/(self.vin_V + sqrt(
            self.vin_V**2 - 4*self.path_resistance_ohm*self.power_target_W))
        conduction = current**2*self.path_resistance_ohm
        losses = {'path_conduction_J': conduction,
                  'protection_monitor_J': self.protection_monitor_W}
        source = self.power_target_W + sum(losses.values())
        return {'circuit': asdict(self), 'violations': [],
                'part_numbers': {'bridge': 'Passive protected DC feed (unqualified)',
                                 'inductor': 'Low-resistance DC distribution (assumed 1 mΩ total)',
                                 'controller': 'Protection / monitor budget (assumed)'},
                'time_domain': {'window_duration_s': 1.},
                'energy': {'source_W': source, 'load_W': self.power_target_W,
                           'loss_stages_J': losses, 'net_loss_pct': 100*sum(losses.values())/source},
                'model_class': 'native-voltage direct DC feed, steady resistive path',
                'source_boundary': 'Compatible DC source terminals; upstream conversion excluded',
                'output_V': self.vin_V-current*self.path_resistance_ohm,
                'hardware_validated': False}

PREVIOUS_FEED = DirectFeed()


@dataclass(frozen=True)
class PairedFeed(DirectFeed):
    """Use the geometry and shared bias budget of the installed harness."""
    path_resistance_ohm: float = FEEDER.solve()['path_ohm']
    protection_monitor_W: float = FEEDER.solve()['bias_W']

    def electrical(self):
        feed = FEEDER.solve(self.vin_V, self.power_target_W)
        if (self.path_resistance_ohm != feed['path_ohm'] or
                self.protection_monitor_W != feed['bias_W']):
            raise ValueError('Feeder parameters do not match installed geometry')
        result = super().electrical()
        result.update(distribution=feed, output_V=feed['output_V'])
        result['part_numbers'].update(inductor='FAN1 to HUB1, eight copper pairs',
                                      controller='TPS37 window monitor study plus TVS allowance')
        result['energy'].update(source_W=feed['source_W'], net_loss_pct=100*feed['loss_W']/feed['source_W'],
            loss_stages_J={'path_conduction_J':feed['common_W']+feed['parallel_W'],
                           'protection_monitor_J':feed['bias_W']})
        return result


DIRECT_FEED = PairedFeed()
BUS_LOADS_W = (72, 24, 4)
DEFAULT_BUS_W = 24
DIRECT_BANKS = 7
MIN_SCREENED_RATE_HZ = 8.
STUDY_RATES_HZ = (8, 256)
# Explicit additional drive electronics allowance, over and above the event
# source energy already debited in the radial model. Needs bench validation.
DRIVER_OVERHEAD_FRACTION = .10


# Fixed funded event and throughput. Narrowing the equilibrium cavity
# increases pressure at fixed deposited energy. Allow the loaded wall to
# ring down between shots, without crediting its final internal energy.
ARRAY_CASE = replace(EXPANDO_COMPRESSION, radius_m=74e-6, repetition_hz=MIN_SCREENED_RATE_HZ,
                     pulse_energy_j=.20e-6, plasma_source_j=1.40e-6, pulse_sigma_s=1.1e-6,
                     wall_impedance_pa_s_m=2400., duration_s=420e-6)


@lru_cache(maxsize=24)
def _cell(case, feed):
    # The scaled copy below only replaces top-level fields. Never mutate
    # the cached event or its nested waveform data.
    return validate_operating_point(feed, case, _electrical=feed.electrical(), field=True)


def direct_array(case, *, microsystem=DEFAULT_MICROSYSTEM, feed=DIRECT_FEED, pooled=True):
    base = _cell(case, feed)
    op = scale_operating_point(base, DIRECT_BANKS, microsystem=microsystem, pooled=pooled)
    op['event_budget'] = event_budget(op['bubble'])
    micro = op['microsystem']
    op['startup'] = bank_startup(micro if pooled else micro['per_bank_budget'],
                                 managers=micro['pmic_count'])
    # The common 1 MΩ sense path is an instrumentation loss. Its dissipation
    # is never counted as delivered power on this installation.
    op['sense_is_loss'] = True
    overhead = op['pulse_drive_W'] * DRIVER_OVERHEAD_FRACTION
    op['controller_bus_W'] += overhead
    op['microsystem']['controller_bus_W'] += overhead
    op['microsystem']['additional_drive_electronics_W'] = overhead
    op['main_load_W'] -= overhead
    if op['main_load_W'] < 0:
        raise ValueError('Insufficient bus power for drive overhead')
    op['ideal_pulse_return_net_bound_pct'] -= 100*overhead/op['input_W']
    op['power_architecture'] = 'direct_dc_feed'
    op['source_boundary'] = op['electrical']['source_boundary']
    op['bubble_array']['repetition_hz_per_cell'] = case.repetition_hz
    op['bubble_array']['drive_overhead_fraction_assumed'] = DRIVER_OVERHEAD_FRACTION
    # Maximum upstream loss consistent with the target, if an upstream
    # converter is needed. It cannot be silently excluded from a full-system claim.
    useful = op['main_load_W'] + LiveSession._useful_recovery_rate(op)
    upstream_budget = max(0., useful/(1-NET_LOSS_TARGET_PCT/100)-op['input_W'])
    op['upstream_loss_budget_W'] = upstream_budget
    op['minimum_upstream_efficiency_pct'] = 100*op['input_W']/(op['input_W']+upstream_budget)
    op['distribution'] = op['electrical'].get('distribution')
    op['validity'] += (f'; conditional native-voltage DC feed; {feed.path_resistance_ohm*1e3:.5f} mΩ distribution, '
                       f'{feed.protection_monitor_W*1e3:.3f} mW protection/monitor and 10% extra driver loss assumed; '
                       'upstream source regulation is excluded and unverified')
    return op


def at_bus_load(op, load_w):
    """Re-solve the protected feed. Event rate and all array debits stay fixed."""
    if type(load_w) is not int or load_w not in BUS_LOADS_W:
        raise ValueError('Expected 72, 24 or 4 W at HUB1')
    if load_w == op['converter_output_W']:
        return op
    if not op.get('distribution') or op['microsystem']['pmic_count'] != 1:
        raise ValueError('Load selection requires the paired feed and shared harvester')
    feed = replace(DIRECT_FEED, power_target_W=load_w)
    e = feed.electrical()
    new = dict(op, circuit=asdict(feed), electrical=e, distribution=e['distribution'],
               converter_loss_breakdown_W=e['energy']['loss_stages_J'],
               input_W=e['energy']['source_W'], converter_loss_pct=e['energy']['net_loss_pct'],
               converter_output_W=load_w, main_load_W=load_w-op['pulse_drive_W']-op['controller_bus_W'])
    if new['main_load_W'] < 0:
        raise ValueError('Insufficient bus power')
    new['ideal_pulse_return_net_bound_pct'] = 100*(load_w-new['input_W']-new['controller_bus_W'])/new['input_W']
    useful = new['main_load_W'] + LiveSession._useful_recovery_rate(new)
    budget = max(0., useful/(1-NET_LOSS_TARGET_PCT/100)-new['input_W'])
    new['upstream_loss_budget_W'] = budget
    new['minimum_upstream_efficiency_pct'] = 100*new['input_W']/(new['input_W']+budget)
    return new


def scale_operating_point(base, banks, *, microsystem=DEFAULT_MICROSYSTEM, pooled=False):
    """Replicate a solved, isolated cell and explicitly debit every bank."""
    if type(banks) is not int or not 1 <= banks <= MAX_BANKS:
        raise ValueError('Bank count outside array screening limits')
    cells = banks * CELLS_PER_BANK
    if base.get('bubble_array'):
        raise ValueError('Expected a single-cell operating point')
    rate = base['compression']['repetition_hz']
    bank_budget = microsystem.budget(base['receiver_raw_W'] * CELLS_PER_BANK,
                                     rate * CELLS_PER_BANK)
    micro = {key: value * banks if key.endswith('_W') and isinstance(value, (int, float)) else value
             for key, value in bank_budget.items()}
    # The seven supervisory rails remain powered. Only the post-rectifier
    # path is common. Recompute ESR at the FULL pooled current, as well as
    # the bias of one PMIC and trigger cost at the full array event rate.
    if pooled:
        common = microsystem.budget(base['receiver_raw_W'] * cells, rate * cells)
        for key in ('receiver_rectified_W', 'frontend_esr_loss_W', 'pmic_conversion_loss_W',
                    'pmic_quiescent_consumed_W', 'trigger_consumed_W', 'receiver_to_storage_loss_W',
                    'storage_available_W'):
            micro[key] = common[key]
        bank_budget = {k: bank_budget[k] for k in ('controller_bus_W', 'controller_electronics_W',
                                                   'receiver_rectified_W')}
    micro['pmic_count'] = 1 if pooled else banks
    micro['bank_count'] = banks
    micro['cells_per_bank'] = CELLS_PER_BANK
    micro['per_bank_budget'] = bank_budget
    micro['supervisor_mode'] = ('One supervisor per bank, one shared post-rectifier harvester'
                                if pooled else 'One independent supervisor and harvest PMIC per bank')
    op = dict(base)
    for key in ('pulse_drive_W', 'active_wave_drive_W', 'plasma_drive_W',
                'electronics_raw_recovery_W', 'acoustic_radiation_W', 'legacy_receiver_W',
                'receiver_raw_W', 'acoustic_receiver_W', 'wall_receiver_W',
                'wall_extracted_mechanical_W'):
        op[key] *= cells
    op['microsystem'] = micro
    micro['power_path_control_W'] = POWER_PATH_CONTROL_W
    micro['controller_bus_W'] += POWER_PATH_CONTROL_W
    op['controller_bus_W'] = micro['controller_bus_W']
    op['storage_available_W'] = micro['storage_available_W']
    op['main_load_W'] = op['converter_output_W'] - op['pulse_drive_W'] - op['controller_bus_W']
    if op['main_load_W'] < 0:
        raise ValueError('Insufficient bus power for independent cells')
    if not 0 <= op['storage_available_W'] <= op['receiver_raw_W'] <= op['pulse_drive_W']:
        raise ValueError('Array violates passive source budget')
    op['ideal_pulse_return_net_bound_pct'] = 100 * (op['converter_output_W'] - op['input_W'] - op['controller_bus_W']) / op['input_W']
    radius = base['bubble']['maximum_radius_m']
    case = CompressionCase(**base['compression'])
    gravity = gravity_scales(case, radius)
    bond = gravity['bond']
    shell = base['bubble']['receiver']['shell_radius_m']
    pitch = 2 * shell
    op['bubble_array'] = {
        'cell_count': cells, 'bank_count': banks, 'cells_per_bank': CELLS_PER_BANK,
        'total_event_rate_hz': cells * rate,
        'receiver_tiles_per_cell': base['bubble']['receiver']['tile_count'],
        'total_receiver_tiles': cells * base['bubble']['receiver']['tile_count'], 'cell_pitch_lower_bound_m': pitch,
        'envelope_volume_lower_bound_m3': cells * pitch**3,
        'max_radius_bond_number': bond, 'gravity_negligible_screen': bond < .01,
        'peak_expansion': dict(**gravity, radius_m=radius, volume_ratio=(radius/case.radius_m)**3,
                               stored_j=storage(case, radius)),
        'gravity_energy_credit_W': 0., 'acoustic_isolation_assumed': True,
        'source_funded': True, 'hardware_validated': False,
        'auxiliary_load_demand_W': AUXILIARY_LOAD_DEMAND_W,
        'auxiliary_load_assumed_available': True,
        'recovery_target_pct': RECOVERY_TARGET_PCT,
        'net_loss_target_pct': NET_LOSS_TARGET_PCT,
        'per_cell_drive_W': base['pulse_drive_W'],
        'per_cell_rectified_W': base['receiver_raw_W'],
    }
    op['validity'] += '; independent-cell array with assumed acoustic isolation and grouped PMICs; no gravitational energy credit'
    return op


def recovery_pct(op):
    return 100 * LiveSession._useful_recovery_rate(op) / op['input_W']


def smallest_array(base):
    """Select minimum bank count meeting the useful-return target; otherwise best feasible return."""
    best = None
    for banks in range(1, MAX_BANKS + 1):
        try:
            op = scale_operating_point(base, banks)
        except ValueError:
            break
        if best is None or recovery_pct(op) > recovery_pct(best):
            best = op
        if recovery_pct(op) >= RECOVERY_TARGET_PCT:
            return op
    if best is None:
        raise ValueError('No feasible isolated array')
    return best


@lru_cache(maxsize=2)
def design_expando_operating_point(rate_hz=8):
    if rate_hz not in STUDY_RATES_HZ:
        raise ValueError("Unsupported array event rate")
    return direct_array(replace(ARRAY_CASE, repetition_hz=rate_hz))


def _return_case(rate_hz, thermal_uj, sigma_us, impedance):
    # Maintain 0.05 µJ for the active train, partition the other 1.60 µJ.
    return replace(ARRAY_CASE, repetition_hz=rate_hz, plasma_source_j=thermal_uj*1e-6,
                   pulse_energy_j=(1.6-thermal_uj)*1e-6,
                   pulse_sigma_s=sigma_us*1e-6, wall_impedance_pa_s_m=impedance)


@lru_cache(maxsize=2)
def high_return_point(rate_hz=8):
    """Solve just the validated fixed-energy winner for an interactive switch."""
    if rate_hz not in STUDY_RATES_HZ:
        raise ValueError("Unsupported array event rate")
    op = direct_array(_return_case(rate_hz, 1.55, 1.1, 3000.))
    op['profile_mode'] = 'high_return'
    return op


@lru_cache(maxsize=2)
def screened_profiles(rate_hz=8):
    """Maximize returned watts without slowing, diluting, or raising input."""
    best = design_expando_operating_point(rate_hz)
    trials = []
    feasible = []
    for plasma, sigma, z in product((1.40, 1.50, 1.55), (1.1, 1.25, 1.4), (2400., 3000.)):
        case = _return_case(rate_hz, plasma, sigma, z)
        record = dict(plasma_uJ=plasma, width_us=sigma, impedance_pa_s_m=z)
        trials.append(record)
        try:
            trial = (design_expando_operating_point(rate_hz) if (plasma, sigma, z) == (1.4, 1.1, 2400.)
                     else direct_array(case))
        except (ValueError, ArithmeticError) as exc:
            record['rejected'] = str(exc)
            continue
        b = trial['bubble']
        depth = 100*(1-b['minimum_radius_m']/case.radius_m)
        returned = LiveSession._useful_recovery_rate(trial)
        record.update(contraction_pct=depth, useful_recovery_W=returned,
                      peak_radius_ratio=b['maximum_radius_m']/case.radius_m,
                      loss_pct=LiveSession._loss_pct(trial))
        # Leave 0.05 R0 of headroom below the underlying ODE expansion limit.
        if depth < MIN_REQUIRED_CONTRACTION_PCT or record['peak_radius_ratio'] > 1.75:
            record['rejected'] = 'Excursion outside design margin'
        elif not trial['startup']['screen_passed']:
            record['rejected'] = 'Insufficient cold-start input'
        else:
            feasible.append(trial)
            if (returned > LiveSession._useful_recovery_rate(best)
                    and LiveSession._loss_pct(trial) < LiveSession._loss_pct(best)):
                best = trial
    return trials, feasible, best


@lru_cache(maxsize=2)
def optimize_expando(rate_hz=8):
    trials, _, best = screened_profiles(rate_hz)
    tested = len(trials)
    loss = LiveSession._loss_pct(best)
    return {'found': True, 'tested': tested, 'operating': best, 'trials': trials,
            'useful_recovery_W': LiveSession._useful_recovery_rate(best),
            'instantaneous_loss_pct': loss, 'recovery_pct': recovery_pct(best),
            'target_0p01_recovery_met': recovery_pct(best) >= RECOVERY_TARGET_PCT,
            'target_0p01_loss_met': loss <= NET_LOSS_TARGET_PCT,
            'cell_count': best['bubble_array']['cell_count'],
            'compression_depth_pct': 100 * (1 - best['bubble']['minimum_radius_m'] / best['bubble']['radius_m']),
            'wall_impedance_pa_s_m': best['compression']['wall_impedance_pa_s_m'],
            'converter_loss_floor_pct': best['converter_loss_pct'],
            'repetition_hz_per_cell': best['compression']['repetition_hz'],
            'source_boundary': best['source_boundary'],
            'upstream_loss_budget_W': best['upstream_loss_budget_W']}


# A smaller equilibrium bubble permits a lower drive at the same event rate.
# Keep the DC path, transducer efficiencies, actuator overhead and all 224
# chambers unchanged. Leave 10% margin above the average cold-start screen.
STARTUP_MARGIN = 1.10


def low_drive_case(rate_hz, radius_um, thermal_nj):
    if rate_hz not in STUDY_RATES_HZ:
        raise ValueError("Unsupported array event rate")
    drive = 1e-9 if rate_hz == 8 else 10e-9
    return replace(ARRAY_CASE, repetition_hz=rate_hz, radius_m=radius_um * 1e-6,
                   pulse_energy_j=drive, active_wave_source_j=drive,
                   plasma_source_j=thermal_nj * 1e-9, pulse_sigma_s=.8e-6,
                   wall_impedance_pa_s_m=3000.)


def low_drive_screen(op):
    b, bank = op['bubble'], op['startup']
    if (100 * (1 - b['minimum_radius_m'] / b['radius_m']) < MIN_REQUIRED_CONTRACTION_PCT
            or b['maximum_radius_m'] > 1.75 * b['radius_m']):
        return 'Excursion outside design margin'
    if (not bank['screen_passed'] or
            bank['input_after_esr_W_pooled'] < STARTUP_MARGIN * bank['minimum_input_W_pooled']):
        return 'Insufficient startup margin'
    if LiveSession._useful_recovery_rate(op) <= 0:
        return 'No steady delivery'
    return None


@lru_cache(maxsize=2)
def screen_low_drive(rate_hz):
    """Minimize total DC deficit over a finite drive and gas fill study."""
    trials, feasible = [], []
    # At 8 Hz hold the new 140 nJ pulse fixed and match wall loading.
    # At 256 Hz keep the larger 10 nJ acoustic inputs and vary thermal energy.
    if rate_hz == 8:
        candidates = ((r, 138, z) for r,z in product((32,33,34,35), (1800,2200,2600,3000)))
    else:
        candidates = ((r, q, 3000) for r,q in product((52,53,54), (280,300,320,340,360,380)))
    for radius, thermal, z in candidates:
        case = low_drive_case(rate_hz, radius, thermal)
        if rate_hz == 8:
            case = replace(case, pulse_sigma_s=.45e-6, wall_impedance_pa_s_m=float(z))
        row = dict(radius_um=radius, thermal_nJ=thermal, impedance_pa_s_m=z)
        trials.append(row)
        try:
            op = direct_array(case)
        except (ArithmeticError, ValueError) as exc:
            row['rejected'] = str(exc)
            continue
        b = op['bubble']
        useful = LiveSession._useful_recovery_rate(op)
        row.update(contraction_pct=100 * (1 - b['minimum_radius_m'] / b['radius_m']),
                   peak_radius_ratio=b['maximum_radius_m'] / b['radius_m'],
                   pooled_input_W=op['startup']['input_after_esr_W_pooled'],
                   useful_recovery_W=useful, deficit_W=op['input_W'] - op['main_load_W'] - useful)
        reason = low_drive_screen(op)
        if reason:
            row['rejected'] = reason
        else:
            feasible.append(op)
    if not feasible:
        raise ValueError('No low-drive candidate met the start and motion screens')
    return trials, min(feasible, key=LiveSession._loss_pct)


@lru_cache(maxsize=2)
def low_loss_point(rate_hz=8):
    """Solve the selected case on startup without repeating the full sweep.

    tools/export_sim.py repeats the complete study at each rate and checks
    that these live presets still match its minimum.
    """
    if rate_hz == 8:
        case = replace(low_drive_case(8, 33, 138), pulse_sigma_s=.45e-6, wall_impedance_pa_s_m=2200.)
    else:
        case = low_drive_case(rate_hz, 52, 340)
    op = direct_array(case)
    reason = low_drive_screen(op)
    if reason:
        raise ValueError(reason)
    op['profile_mode'] = 'low_loss'
    return op
