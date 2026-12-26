"""Independent checks of the installed array against the live model. No KiCad needed."""

import csv
import unittest
from collections import defaultdict
from pathlib import Path

from electronics.distribution import FEEDER
from expando import BUS_LOADS_W, at_bus_load, design_expando_operating_point
from live_runtime import BAT_CAP_J, CAP_F, CAP_LEAK_OHM, CAP_LOAD_OHM

HW = Path(__file__).resolve().parents[1] / 'hardware'


def records(name):
    with (HW / name).open(encoding='utf-8-sig', newline='') as f:
        yield from csv.DictReader(f)


class HardwareTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.op = design_expando_operating_point()
        cls.array = cls.op['bubble_array']
        cls.nets = defaultdict(list)
        cls.parts = defaultdict(list)
        for row in records('connections.csv'):
            cls.nets[row['net']].append(row)
            cls.parts[row['reference']].append(row)

    def test_all_pins_and_placements_listed_once(self):
        placements = list(records('parts.csv'))
        self.assertCountEqual((p['Reference'] for p in placements), list(self.parts))
        for part in placements:
            ref = part['Reference']
            pins = self.parts[ref]
            self.assertEqual(sorted(int(p['pin']) for p in pins), list(range(1, len(pins) + 1)), ref)
            for pin in pins:
                self.assertEqual(
                    (part['Value'], part['Footprint']), (pin['value'], 'BubbleForge:' + pin['model']), ref
                )
        covered = []
        for group in records('BOM.csv'):
            refs = group['References'].split()
            self.assertEqual(len(refs), int(group['Qty']))
            for ref in refs:
                self.assertEqual(len(self.parts[ref]), int(group['Ports each']), ref)
                self.assertEqual(group['Footprint'], 'BubbleForge:' + self.parts[ref][0]['model'], ref)
            covered.extend(refs)
        self.assertCountEqual(covered, list(self.parts))

    def test_electrical_values_match_the_runtime(self):
        values = {ref: pins[0]['value'] for ref, pins in self.parts.items()}
        start = self.op['startup']
        rails = self.op['microsystem']['component_assumptions']
        self.assertEqual(values['J1'], f"{self.op['circuit']['vin_V']:g} V DC")
        self.assertEqual(values['C1'], f'{CAP_F * 1e6:g} uF')
        self.assertEqual(values['R1'], f'{CAP_LOAD_OHM / 1e6:g} M ohm')
        self.assertEqual(values['R2'], f'{CAP_LEAK_OHM / 1e6:g} M ohm')
        self.assertEqual(values['PATH1'], f"{start['buffer_hold_V']:g} V threshold")
        self.assertEqual(values['AUX1'], f"{self.array['auxiliary_load_demand_W'] * 1e3:g} mW limit")
        charge, voltage = values['BT1'].split(' mAh / ')
        self.assertAlmostEqual(float(charge) * 3.6 * float(voltage.removesuffix(' V')), BAT_CAP_J)
        self.assertEqual(values['CIN1'], f"{start['input_cap_F'] * 1e6:g} uF")
        self.assertEqual(values['COUT1'], f"{start['storage_cap_F'] * 1e6:g} uF")
        for b in range(1, self.array['bank_count'] + 1):
            self.assertEqual(values[f'PR{b}'], f"{rails['low_voltage_buffer_v']:g} V buffer")
            self.assertEqual(values[f'REG{b}'], f"{rails['logic_v']:g} V logic")

    def test_no_floating_pins_or_competing_sources(self):
        for name, pins in self.nets.items():
            self.assertTrue(name)
            self.assertGreater(len(pins), 1, name)
            self.assertEqual(sum(p['type'] in ('output', 'power_out') for p in pins), 1, name)
            self.assertTrue(
                all(p['type'] in ('input', 'output', 'power_in', 'power_out') for p in pins), name
            )

    def check_net(self, name, source, *sinks):
        pins = self.nets[name]
        self.assertCountEqual(
            [p['reference'] for p in pins if p['type'] in ('output', 'power_out')], [source], name
        )
        self.assertCountEqual([p['reference'] for p in pins], [source, *sinks], name)

    def test_common_feed_and_return(self):
        self.check_net('VIN', 'J1', 'F1')
        self.check_net('FUSED', 'F1', 'TVS1', 'MON1')
        self.check_net('HOT', 'MON1', 'FAN1')
        self.check_net('SRC_RET', 'J1', 'TVS1', 'MON1', 'FAN1')
        banks = range(1, self.array['bank_count'] + 1)
        drivers = [f'DRV{i}' for i in range(1, self.array['cell_count'] + 1)]
        self.check_net('BUS', 'HUB1', 'LOAD1', 'PATH1', *drivers, *(f'PR{b}' for b in banks))
        # The local ground must join the source return only through the harness.
        source = {'J1', 'F1', 'TVS1', 'MON1', 'FAN1'}
        self.check_net('GND', 'HUB1', *(self.parts.keys() - source - {'L1', 'HUB1'}))

    def test_external_feeder(self):
        wires = list(records('feeders.csv'))
        feed = FEEDER.solve()
        self.assertEqual(len(wires), feed['pairs'] * 2)
        self.assertEqual(feed['pairs'], 8)
        conductance = defaultdict(float)
        copper_w = 0.
        for index, wire in enumerate(wires):
            lane, polarity = divmod(index, 2)
            name = ('SUP', 'RET')[polarity] + str(lane + 1)
            self.assertEqual(wire['net'], name)
            self.assertEqual(wire['role'], ('supply', 'return')[polarity])
            self.assertEqual(int(wire['pair']), lane+1)
            self.check_net(name, 'FAN1', 'HUB1')
            for ref, end in (('FAN1', 'source_end'), ('HUB1', 'load_end')):
                pin = next(p for p in self.nets[name] if p['reference'] == ref)
                self.assertEqual(wire[end], f"{ref}.{pin['pin']}")
                self.assertEqual(pin['function'], name)
            length = float(wire['length_mm']) * 1e-3
            area = float(wire['width_mm']) * float(wire['thickness_mm']) * 1e-6
            self.assertEqual(length, feed['length_mm'] * 1e-3)
            self.assertEqual(area, feed['area_mm2'] * 1e-6)
            self.assertEqual(float(wire['temperature_C']), feed['copper_degC'])
            rho = float(wire['rho20_ohm_m'])
            rho *= 1 + float(wire['alpha_per_C']) * (float(wire['temperature_C']) - 20)
            resistance = rho * length / area
            self.assertAlmostEqual(resistance, float(wire['resistance_ohm']), delta=1e-14)
            self.assertAlmostEqual(resistance, feed['single_bar_ohm'], delta=1e-14)
            conductance[wire['role']] += 1/resistance
            copper_w += feed['lane_A']**2 * resistance
        loop = 1/conductance['supply'] + 1/conductance['return']
        self.assertAlmostEqual(loop, feed['parallel_ohm'], delta=1e-14)
        self.assertAlmostEqual(copper_w, feed['parallel_W'], delta=1e-14)
        self.assertAlmostEqual(loop + 0.5e-3, feed['path_ohm'], delta=1e-14)

    def test_independent_cell_drives_and_dual_receivers(self):
        cells = self.array['cell_count']
        for prefix in ('DRV', 'CELL', 'WALL', 'RX', 'BR'):
            self.assertEqual(
                {r for r in self.parts if r.startswith(prefix)}, {f'{prefix}{i}' for i in range(1, cells + 1)}
            )
        for i in range(1, cells + 1):
            bank_index, lane = divmod(i - 1, self.array['cells_per_bank'])
            bank = bank_index + 1
            self.check_net(f'FIRE{i}', f'SEQ{bank}', f'DRV{i}')
            for drive in ('PREP', 'WAVE', 'HEAT'):
                self.check_net(f'{drive}{i}', f'DRV{i}', f'CELL{i}')
            self.check_net(f'M_WALL{i}', f'CELL{i}', f'WALL{i}')
            self.check_net(f'M_SHELL{i}', f'CELL{i}', f'RX{i}')
            self.check_net(f'AC_W{i}', f'WALL{i}', f'BR{i}')
            self.check_net(f'AC_S{i}', f'RX{i}', f'BR{i}')
            self.check_net(f'DC{i}', f'BR{i}', f'COL{bank}')
            self.assertCountEqual([p['function'] for p in self.nets[f'FIRE{i}']], [f'Q{lane+1}', 'FIRE'])
            self.assertCountEqual([p['function'] for p in self.nets[f'DC{i}']], ['DC', f'IN{lane+1}'])

    def test_bank_power_control_and_storage(self):
        for b in range(1, self.array['bank_count'] + 1):
            self.check_net(f'LV{b}', f'PR{b}', f'REG{b}')
            self.check_net(f'LOGIC{b}', f'REG{b}', f'HALL{b}', f'CMP{b}', f'MCU{b}', f'SEQ{b}')
            self.check_net(f'INTERLOCK{b}', f'HALL{b}', f'CMP{b}')
            self.check_net(f'PERMIT{b}', f'CMP{b}', f'MCU{b}')
            self.check_net(f'ENABLE{b}', f'MCU{b}', f'SEQ{b}')
            self.check_net(f'RAW{b}', f'COL{b}', 'OR1')
            self.assertCountEqual([p['function'] for p in self.nets[f'RAW{b}']], ['DC', f'IN{b}'])

    def test_pooled_harvester_and_gated_buffer(self):
        for model, ref in [('Combiner', 'OR1'), ('Harvester', 'PM1'), ('InputCap', 'CIN1'),
                           ('OutputCap', 'COUT1'), ('BoostCoil', 'L1')]:
            self.assertEqual([r for r, pins in self.parts.items() if pins[0]['model'] == model], [ref])
        self.check_net('POOL', 'OR1', 'CIN1', 'L1', 'PM1')
        self.check_net('BOOST1', 'L1', 'PM1')
        self.check_net('STORE1', 'PM1', 'COUT1')
        self.check_net('BUFFER', 'PM1', 'C1', 'R1', 'R2', 'PATH1')
        pm_outputs = {p['function']: p['net'] for p in self.parts['PM1'] if p['type'] == 'power_out'}
        self.assertEqual(pm_outputs, {'VSTOR': 'STORE1', 'GATED': 'BUFFER'})
        self.check_net('CHARGE', 'PATH1', 'BT1')
        self.check_net('AUX', 'PATH1', 'AUX1')

    def test_one_startup_reserve_for_all_installed_load_settings(self):
        self.assertEqual(max(BUS_LOADS_W), 72)
        for load in BUS_LOADS_W:
            op = at_bus_load(self.op, load)
            start, micro = op['startup'], op['microsystem']
            self.assertEqual(micro['bank_count'], len(self.parts['OR1']) - 2)
            self.assertEqual(start['pmic_count'], 1)
            self.assertEqual(micro['pmic_count'], 1)
            self.assertEqual(start['input_voltage_V_assumed'], 1.)
            self.assertAlmostEqual(start['total_reserve_J'], start['reserve_J_per_pmic'])
            self.assertAlmostEqual(start['input_after_esr_W_pooled'],
                                   op['receiver_raw_W'] - micro['frontend_esr_loss_W'])
            self.assertAlmostEqual(load, op['main_load_W'] + op['controller_bus_W'] + op['pulse_drive_W'])

    def test_every_tile_connected_to_its_own_shell(self):
        count = self.array['receiver_tiles_per_cell']
        seen = set()
        for row in records('tiles.csv'):
            tile = row['tile']
            self.assertNotIn(tile, seen)
            seen.add(tile)
            shell, index = divmod(int(tile.removeprefix('T')) - 1, count)
            i = shell + 1
            self.assertTrue(1 <= i <= self.array['cell_count'])
            self.assertEqual(
                row,
                dict(
                    tile=f'T{shell * count + index + 1}',
                    shell=f'RX{i}',
                    index=str(index + 1),
                    acoustic=f'M_SHELL{i}',
                    positive=f'AC_S{i}',
                    negative='GND',
                ),
            )
        self.assertEqual(len(seen), self.array['total_receiver_tiles'])


if __name__ == '__main__':
    unittest.main()
