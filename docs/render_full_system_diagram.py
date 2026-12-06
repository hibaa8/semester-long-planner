"""Render a presentation-friendly PNG of the architecture in full-system-diagram.md."""
from PIL import Image, ImageDraw, ImageFont
from pathlib import Path
import textwrap

OUT = Path(__file__).with_name('full-system-diagram.png')
W, H = 3200, 2550
im = Image.new('RGB', (W, H), '#ffffff')
d = ImageDraw.Draw(im)
REG = '/System/Library/Fonts/Supplemental/Arial.ttf'
BOLD = '/System/Library/Fonts/Supplemental/Arial Bold.ttf'
def font(size, bold=False): return ImageFont.truetype(BOLD if bold else REG, size)

NAVY='#17243d'; BLUE='#2458d3'; PALE='#eef3fc'; LINE='#cbd7eb'; MUTED='#52627c'
GREEN='#e8f5ee'; GLINE='#64a581'; GOLD='#fff3dd'; OLINE='#dca53f'; GRAY='#f4f5f7'

def text(x,y,s,size=28,color=NAVY,bold=False,maxw=None,leading=1.3):
    f=font(size,bold)
    lines=[]
    for para in s.split('\n'):
        words=para.split(); line=''
        for word in words:
            test=(line+' '+word).strip()
            if maxw and d.textbbox((0,0),test,font=f)[2]>maxw and line:
                lines.append(line); line=word
            else: line=test
        lines.append(line)
    for line in lines:
        d.text((x,y),line,font=f,fill=color); y+=int(size*leading)
    return y

def rect(x,y,w,h,title,body='',fill=PALE,stroke=LINE,title_size=29,body_size=24):
    d.rounded_rectangle((x,y,x+w,y+h),radius=22,fill=fill,outline=stroke,width=3)
    text(x+24,y+19,title,title_size,NAVY,True,maxw=w-48)
    if body: text(x+24,y+72,body,body_size,MUTED,maxw=w-48,leading=1.2)

def arrow(x1,y1,x2,y2,color=BLUE,width=5):
    d.line((x1,y1,x2,y2),fill=color,width=width)
    import math
    a=math.atan2(y2-y1,x2-x1); L=15; B=8
    pts=[(x2,y2),(x2-L*math.cos(a)+B*math.sin(a),y2-L*math.sin(a)-B*math.cos(a)),
         (x2-L*math.cos(a)-B*math.sin(a),y2-L*math.sin(a)+B*math.cos(a))]
    d.polygon(pts,fill=color)

def section(y,label):
    text(105,y,label,28,BLUE,True)
    d.line((105,y+45,W-105,y+45),fill=LINE,width=3)

text(105,65,'Semester Planner · full system',54,NAVY,True)
text(107,130,'Signed-in deployment · request paths, controls, data and integrations',27,MUTED)

section(220,'01  ENTRY AND IDENTITY')
entry=[
 ('Student','Requests, reviews and selects'),
 ('React browser app','Chat · profile · schedule · traces'),
 ('Vercel / FastAPI','One origin · /v1 endpoints'),
 ('Identity boundary','Verify Supabase token · scope UUID'),
 ('Triage','Typed route or local rules')]
ex=[105,735,1365,1995,2625]; ew=470; ey=300
for (title,body),x in zip(entry,ex): rect(x,ey,ew,170,title,body)
for x in ex[:-1]: arrow(x+ew+8,ey+85,x+ew+145,ey+85)

section(535,'02  NEW PLAN OR PLAN REVISION')
text(106,595,'New plan enters at Preferences. A revision first rechecks saved candidates; if none fit, it rejoins the pipeline.',24,MUTED)
pipeline=[
 ('Preferences','Profile · completed courses · Bulletin rules'),
 ('Scheduling','Open sections · up to 10 combinations'),
 ('Validator','Status · prerequisites · credits · time conflicts'),
 ('Teacher','CULPA matched to course + instructor'),
 ('Evaluation','Degree · load · interests · workload'),
 ('Proposal','Ranked plan · alternatives · rationale'),
 ('Selection','Student approves; revalidate, then save')]
pw=405; pg=34; px=105; py=665
for i,(title,body) in enumerate(pipeline):
    x=px+i*(pw+pg); rect(x,py,pw,270,title,body,fill=GOLD if title in ('Validator','Selection') else PALE,
                    stroke=OLINE if title in ('Validator','Selection') else LINE,body_size=23)
    if i: arrow(x-pg+3,py+135,x-8,py+135)
text(105,973,'Invalid candidates return rejection codes. Selected schedules are checked again against current catalog and constraints.',25,MUTED)

section(1060,'03  OTHER REQUEST PATHS')
cols=[105,1155,2205]; cw=890
rect(cols[0],1140,cw,230,'Academic research','Catalog · policy · matched reviews · restricted public search. Returns a cited answer or an evidence gap.',body_size=25)
rect(cols[1],1140,cw,230,'Saved plan and semester help','Reads the selected plan and semester items. Answers questions or prepares an action preview.',body_size=25)
rect(cols[2],1140,cw,230,'One Shot comparison','Single-model proposal → shared validator → blind A/B judge using the same rubric and evidence.',body_size=25)
rect(cols[0],1420,cw,170,'Transcript intake','Backend extracts rows locally; student reviews course codes before profile save.',fill=GRAY,body_size=24)
rect(cols[1],1420,cw,170,'Exact-preview approval','Separate OAuth consent and approval gate before Gmail send or Calendar write.',fill=GOLD,stroke=OLINE,body_size=24)
rect(cols[2],1420,cw,170,'Run traces','Middleware records stage summaries, scores and rejection codes without sensitive content.',fill=GRAY,body_size=24)
arrow(cols[1]+cw//2,1370,cols[1]+cw//2,1410,color=OLINE)

section(1665,'04  STORAGE AND EXTERNAL SERVICES')
d.rounded_rectangle((105,1745,1550,2350),radius=24,fill=GREEN,outline=GLINE,width=3)
text(140,1775,'Private Supabase Postgres · planner schema',32,NAVY,True)
data=[('users · preferences','Verified student profile'),('courses · classes','Term catalog snapshots'),
      ('schedules · schedule_classes','Draft and selected plans'),('run_state','Conversations · traces · drafts · consent')]
for i,(a,b) in enumerate(data):
    x=140+(i%2)*690; y=1840+(i//2)*220
    rect(x,y,650,175,a,b,fill='#ffffff',stroke=GLINE,body_size=23)
text(140,2273,'Browser clients do not access this private schema directly.',23,MUTED)

d.rounded_rectangle((1650,1745,3095,2350),radius=24,fill=GRAY,outline=LINE,width=3)
text(1685,1775,'External sources and services',32,NAVY,True)
external=[('Columbia Bulletin','Degree rules and policies'),('Course Directory','Sections · times · seats'),
          ('CULPA','Course + professor reviews'),('OpenAI','Routing · research · drafting · judge'),
          ('Google FreeBusy','Primary calendar busy intervals'),('Gmail / Calendar','Separate scopes · approved writes')]
for i,(a,b) in enumerate(external):
    x=1685+(i%2)*690; y=1840+(i//2)*155
    rect(x,y,650,130,a,b,fill='#ffffff',stroke=LINE,title_size=25,body_size=20)

text(105,2420,'Control: deterministic Python validation  ·  Storage: owner-scoped server access  ·  Actions: explicit student approval',25,MUTED)
im.save(OUT,optimize=True)
print(OUT)
