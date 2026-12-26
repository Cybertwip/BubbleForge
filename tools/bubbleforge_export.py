"""Validate and export the active Rev B review board."""
import csv
from pathlib import Path
import subprocess
import tempfile
import zipfile

if __package__:
    from .bubbleforge_board import CLI, ROOT, validate
    from .bubbleforge import board_parameters
else:
    from bubbleforge_board import CLI, ROOT, validate
    from bubbleforge import board_parameters


HARDWARE = [
    'hardware/'+item for item in (
        'README.md', 'connections.csv', 'BOM.csv', 'Bubble Forge.kicad_pro',
        'Bubble Forge.kicad_pcb', 'Bubble Forge.kicad_sch', 'Bubble Forge.kicad_sym', 'sym-lib-table')
]
SUPPORT = [
    'docs/BubbleForge.pdf', 'docs/BubbleForge-3D.png', 'docs/Simulator.png', 'docs/BubbleForgeWiring.png',
    'tools/bubbleforge.py', 'tools/bubbleforge_board.py', 'tools/bubbleforge_export.py',
    'assets/bubbleforge.json', 'tests/test_bubbleforge.py', 'circuits/BubbleForge.cir',
    'research/bubbleforge_corners.csv', 'tools/render_hardware.sh'
]


def export():
    name = 'BubbleForge'
    hw = ROOT/'hardware'
    dist = ROOT/'dist'
    dist.mkdir(exist_ok=True)
    target = dist/f'{name}-Prototype.zip'
    with tempfile.TemporaryDirectory(prefix='review5-') as directory:
        temp = Path(directory)
        def run(action, output, *options):
            kind = action.split()[0]
            source = hw/f'Bubble Forge.kicad_{kind}'
            subprocess.run([CLI,*action.split(),*options,'-o',str(temp/output)+('/' if not output else ''),source],check=True)

        components = validate(hw/'Bubble Forge.kicad_sch', hw/'Bubble Forge.kicad_pcb', temp)
        board_parameters(hw)
        run('pcb export gerbers','','--no-protel-ext','--layers',
            'F.Cu,B.Cu,F.Mask,B.Mask,F.Paste,F.Silkscreen,B.Silkscreen,Edge.Cuts')
        run('pcb export drill','','--excellon-units','mm','--generate-map','--map-format','pdf')
        run('pcb export step',f'{name}.step','--include-pads','--include-tracks',
            '--include-silkscreen','--include-soldermask')
        step = (temp/f'{name}.step').read_text()
        if not step.rstrip().endswith('END-ISO-10303-21;') or step.count('NEXT_ASSEMBLY_USAGE_OCCURRENCE(') < len(components):
            raise ValueError('Incomplete STEP assembly')
        run('pcb export pos',f'{name}-pos.csv','--format','csv','--units','mm','--side','both')
        with (temp/f'{name}-pos.csv').open(newline='') as f:
            refs = [r[0] for r in list(csv.reader(f))[1:]]
        if sorted(refs)!=sorted(components):
            raise ValueError('Assembly positions incomplete')
        if len(list(temp.glob('*.gbr')))!=8 or not list(temp.glob('*.drl')):
            raise ValueError('Missing Gerber or drill export')
        with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED) as z:
            for item in sorted(temp.iterdir()):
                z.write(item,item.name)
            for item in HARDWARE + SUPPORT:
                z.write(ROOT/item, item)
            z.writestr('READ-ME-FIRST.txt',
                       'Bubble Forge, revision B. Unbuilt switched recovery prototype.\n'
                       'Read hardware/README.md before reviewing the layout.\n'
                       'J1 and J2 use separate precharges. Never bond FRET to GND.\n'
                       'Simulation only. Timing, device stress and cutoff need bench validation.\n'
                       'No connection to the plasma apparatus.\n')
    with zipfile.ZipFile(target) as z:
        if z.testzip():
            raise ValueError('Archive integrity failure')
    return target


if __name__=='__main__':
    print(export())
