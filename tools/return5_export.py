"""Recheck Return5 and export only its low-voltage prototype review files."""
import csv
from pathlib import Path
import os
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from collections import Counter
import zipfile

ROOT = Path(__file__).resolve().parents[1]
HW = ROOT/'hardware'/'return5'
CLI = os.getenv('KICAD_CLI') or shutil.which('kicad-cli') or '/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli'


def export():
    dist = ROOT/'dist'
    dist.mkdir(exist_ok=True)
    target = dist/'Return5-Prototype.zip'
    with tempfile.TemporaryDirectory(prefix='review5-') as directory:
        temp = Path(directory)
        def run(action, output, *options):
            kind = action.split()[0]
            source = HW/('Return5.kicad_sch' if kind=='sch' else 'Return5.kicad_pcb')
            subprocess.run([CLI,*action.split(),*options,'-o',str(temp/output)+('/' if not output else ''),source],check=True)

        run('sch erc','erc.rpt','--severity-all','--exit-code-violations')
        run('pcb drc','drc.rpt','--schematic-parity','--severity-all','--exit-code-violations')
        run('sch export netlist','Return5.xml','--format','kicadxml')
        doc = ET.parse(temp/'Return5.xml')
        pins = Counter((n.get('ref'), n.get('pin'), net.get('name').removeprefix('/'))
                       for net in doc.findall('nets/net') for n in net.findall('node'))
        with (HW/'connections.csv').open(newline='') as f:
            expected = Counter((r['reference'],r['pin'],r['net']) for r in csv.DictReader(f))
        if pins != expected or len(pins)!=22:
            raise ValueError((pins-expected,expected-pins))
        run('pcb export gerbers','','--no-protel-ext','--layers',
            'F.Cu,B.Cu,F.Mask,B.Mask,F.Paste,F.Silkscreen,B.Silkscreen,Edge.Cuts')
        run('pcb export drill','','--excellon-units','mm','--generate-map','--map-format','pdf')
        run('pcb export step','Return5.step','--include-pads','--include-tracks',
            '--include-silkscreen','--include-soldermask')
        step = (temp/'Return5.step').read_text()
        if not step.rstrip().endswith('END-ISO-10303-21;') or step.count('NEXT_ASSEMBLY_USAGE_OCCURRENCE(') < 12:
            raise ValueError('Incomplete STEP assembly')
        run('pcb export pos','Return5-pos.csv','--format','csv','--units','mm','--side','both')
        with (temp/'Return5-pos.csv').open(newline='') as f:
            refs = [r[0] for r in list(csv.reader(f))[1:]]
        if sorted(refs)!=sorted({p[0] for p in pins}):
            raise ValueError('Assembly positions incomplete')
        if len(list(temp.glob('*.gbr')))!=8 or not list(temp.glob('*.drl')):
            raise ValueError('Missing Gerber or drill export')
        with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED) as z:
            for item in sorted(temp.iterdir()):
                z.write(item,item.name)
            for item in ('README.md','connections.csv','BOM.csv','Return5.kicad_pro',
                         'Return5.kicad_pcb','Return5.kicad_sch'):
                z.write(HW/item, (HW/item).relative_to(ROOT))
            for item in ('docs/Return5.pdf','docs/Return5-3D.png','docs/Return5.md',
                         'docs/Return5.png','docs/Return5Wiring.png','docs/Simulator.png',
                         'docs/Return5RevA.png','docs/Return5LowLoss.png',
                         'tools/return5_measure.py','tools/return5.py',
                         'tools/return5_sequence.py','research/return5_sequence.json',
                         'tools/return5_board.py','tools/return5_export.py','circuits/Return5.cir',
                         'assets/return5.json','tests/test_return5.py'):
                z.write(ROOT/item,item)
            z.writestr('READ-ME-FIRST.txt', 'Return 5, revision A. Unbuilt 5 V passive test PCB.\n'
                       'Review docs/Return5.md and hardware/return5/README.md first.\n'
                       'The board uses diodes. Continuous mode is a theoretical switch study.\n'
                       'No connection to the plasma apparatus. External selector required.\n')
    with zipfile.ZipFile(target) as z:
        if z.testzip():
            raise ValueError('Archive integrity failure')
    return target


if __name__=='__main__':
    print(export())
