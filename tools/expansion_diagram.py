"""Plot the physical registration and electrical budget of Expansion 96."""
from pathlib import Path
import csv
from html import escape
import json

ROOT = Path(__file__).resolve().parents[1]
HW = ROOT/'hardware/expansion96'
D = json.loads((HW/'power.json').read_text())
s = ['''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1400 1060" width="1400" height="1060" role="img" aria-labelledby="title desc">
<title id="title">Expansion 96 · power and chamber map</title>
<desc id="desc">Three banks of 32 expansion pods. Timing and routing for a single channel and an upper bound on mechanical recovery.</desc>
<style>text{font-family:Helvetica,Arial,sans-serif;fill:#e8f1fa} .num{font-family:Menlo,Consolas,monospace} .muted{fill:#9fb6ca} .teal{fill:#58e6c1} .amber{fill:#ffad73}</style>
<rect width="1400" height="1060" fill="#0b121b"/>
<defs><marker id="tip" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L10 5L0 10Z" fill="#84a5bb"/></marker></defs>''']


def label(x,y,t,n=17,cls='',anchor='start',weight='400'):
    s.append(f'<text x="{x}" y="{y}" font-size="{n}" class="{cls}" text-anchor="{anchor}" font-weight="{weight}">{escape(str(t))}</text>')


def box(x,y,w,h,color='#141f2d',stroke='#2c4156',rad=13):
    s.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rad}" fill="{color}" stroke="{stroke}"/>')


def arrow(points):
    s.append(f'<path d="M{points}" stroke="#84a5bb" stroke-width="2" fill="none" marker-end="url(#tip)"/>')


def node(x,y,w,ref,title,kind='teal'):
    box(x,y,w,70,'#1a2a3a')
    label(x+14,y+25,ref,14,'num '+kind)
    label(x+14,y+51,title,18)


label(42,45,'BUBBLE FORGE     /     HARDWARE STUDY     03',15,'teal num')
label(42,97,'Expansion 96',45,weight='700')
label(1358,51,'24 W DC    /    3 × 32 HEADS    /    8 Hz EACH',18,'num','end')
label(1358,90,'Functional interfaces   ·   unqualified for fabrication',18,'amber','end')
box(40,125,642,531)
label(64,165,'Registered pod positions',25,weight='600')
label(64,194,'960 × 640 mm rack   ·   80 mm pitch   ·   top view',17,'muted')
colors = ('#53dec0','#ffbb67','#80c1ff')
for bank,col in enumerate(colors):
    x = 61+202*bank
    box(x,216,195,396,'#0f1925',col)
    label(x+98,245,'BANK '+str(bank+1),16,'num','middle')
with (HW/'chambers.csv').open() as f:
    for row in csv.DictReader(f):
        bank = int(row['bank'])-1
        x = 89+202*bank+(int(row['column'])-1)%4*46
        y = 279+(int(row['row'])-1)*44
        s.append(f'<circle cx="{x}" cy="{y}" r="17.5" stroke="{colors[bank]}" fill="#162635" stroke-width="1.6"/>')
        label(x,y+5,row['cell'][4:],14,'num','middle')
label(64,640,'Frame order     1   →   33   →   65   →   2   →   34   →   66   →   …   →   96',16,'muted')
box(700,125,660,531)
label(724,165,'Source and receiver paths',25,weight='600')
label(724,194,'One channel shown   ·   i = head number   ·   b = bank number',17,'muted')
node(724,218,171,'J1 → HUB1','42.72 V DC')
node(936,218,164,'LIMb','7 W limit')
node(1141,218,193,'CHGi → CPi','Local reservoir')
arrow('895 253H931')
arrow('1100 253H1136')
node(724,334,171,'SYNC1 → SEQb','Timing / inhibit')
node(936,334,164,'DRVi → JHi','Pulse driver')
node(1141,334,193,'CELLi','30 mm source')
arrow('895 369H931')
arrow('1100 369H1136')
arrow('1237 288V310H1018V329')
label(1257,316,'Ready',14,'muted')
node(1141,447,193,'WALLi + RXi','144 shell sites')
node(936,447,164,'BRi → COLb','Rectify / pool')
node(724,447,171,'OR1 → PM1','Shared buffer')
arrow('1237 404V442')
arrow('1141 482H1105')
arrow('936 482H900')
label(723,552,'BUFFER   →   PATH1   →   BT1 or AUX1',17,'teal num')
label(723,594,f"{D['plasma_j']*1000:.3f} mJ plasma over {1e6*D['heating_s']:.3f} µs   ·   {D['peak_mm']:.3f} mm first peak",18)
label(723,625,'Bank good and local readiness are required for each shot.',17,'muted')
box(40,676,1320,340)
label(65,718,'Can the receivers recover more than the drive loses?',26,weight='600')
label(65,753,'Upper bound for the selected chamber pulse. No conversion losses are applied to the recoverable portion.',18,'muted')
x,w = 65,1270
drive=D['total_drive_w']
best=D['receiver_ceiling_w']
split=w*best/drive
box(x,780,split,54,'#176356','#176356',5)
box(x+split,780,w-split,54,'#80472c','#80472c',5)
label(x+16,814,f'{best:.3f} W   /   receiver ceiling',20,weight='600')
label(x+w-16,814,f"{D['irreversible_floor_w']:.3f} W   /   minimum loss",20,anchor='end',weight='600')
s.append('<path d="M700 773V841" stroke="white" stroke-width="2" stroke-dasharray="4 4"/>')
label(700,864,'50%',16,'num','middle')
label(65,865,f'{100*best/drive:.2f}% maximum',17,'teal')
label(1335,865,f'{drive:.3f} W total drive',17,'amber','end')
label(65,910,f"At {1/D['slot_s']:.0f} slots/s the 24 W bus leaves {D['remainder_before_controls_w']:.3f} W before controls and other loads.",20)
label(65,950,'The ceiling excludes driver overhead, input that does not become heat, cooling and viscous dissipation.',18,'muted')
label(65,980,'It includes all remaining cavity work and emitted energy once. Electrical output remains unmeasured.',18,'muted')
label(42,1045,'SOURCE    /    hardware/expansion96     ·     chambers.csv     ·     schedule.csv     ·     power.json',15,'num muted')
s.append('</svg>')
(ROOT/'docs/Expansion96.svg').write_text('\n'.join(s)+'\n')
