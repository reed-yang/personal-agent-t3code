"""Generate the README architecture diagram in light and dark variants."""
# Generates assets/architecture-light.svg and architecture-dark.svg:
#   python3 assets/src/make_arch.py assets
import sys
from xml.sax.saxutils import escape

SANS = '-apple-system, BlinkMacSystemFont, &quot;Segoe UI&quot;, Helvetica, Arial, sans-serif'
MONO = 'ui-monospace, &quot;SF Mono&quot;, SFMono-Regular, Menlo, Consolas, &quot;Liberation Mono&quot;, monospace'

# Colors follow T3 Code's own theme tokens (zinc/neutral grays, blue primary).
THEMES = {
    'light': dict(
        fg='#18181b', muted='#71717b', label='#52525c', line='#71717b',
        panel='#fafafa', panel_stroke='#e4e4e7', card='#ffffff', card_stroke='#e4e4e7',
        stack1='#f4f4f5', stack2='#ececee',
        primary='#1b4ed8', primary_text='#1b4ed8', badge_text='#ffffff',
        hero_fill='#f5f7fd',
        phone_bg='#fcfcfc', phone_stroke='#d4d4d8', island='#18181b', bubble='#ebebed',
    ),
    'dark': dict(
        fg='#f5f5f5', muted='#a1a1a1', label='#a1a1a1', line='#808080',
        panel='#14181e', panel_stroke='#2c3035', card='#1a1e24', card_stroke='#33373d',
        stack1='#171b21', stack2='#15191f',
        primary='#346bf1', primary_text='#74a1ff', badge_text='#ffffff',
        hero_fill='#1d273d',
        phone_bg='#000000', phone_stroke='#3d4145', island='#2a2a2a', bubble='#1e1e1e',
    ),
}

W, H = 960, 564


def build(t):
    out = []
    a = out.append

    def rect(x, y, w, h, rx, fill='none', stroke=None, sw=1, dash=None, extra=''):
        s = f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}"'
        if stroke:
            s += f' stroke="{stroke}" stroke-width="{sw}"'
        if dash:
            s += f' stroke-dasharray="{dash}"'
        a(s + extra + '/>')

    def text(x, y, s, size=12.5, weight=400, fill=None, anchor='start', mono=False):
        fam = f' font-family="{MONO}"' if mono else ''
        anc = f' text-anchor="{anchor}"' if anchor != 'start' else ''
        wt = f' font-weight="{weight}"' if weight != 400 else ''
        a(f'<text x="{x}" y="{y}" font-size="{size}"{wt}{anc}{fam} fill="{fill or t["fg"]}">{escape(s)}</text>')

    def arrow(x1, y1, x2, y2, color='line', sw=1.25, dash=None):
        mk = 'arrow-primary' if color == 'primary' else 'arrow-line'
        d = f' stroke-dasharray="{dash}"' if dash else ''
        a(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{t[color]}" stroke-width="{sw}"{d} marker-end="url(#{mk})"/>')

    def badge(cx, cy, n):
        a(f'<circle cx="{cx}" cy="{cy}" r="8.5" fill="{t["primary"]}"/>')
        text(cx, cy + 3.9, str(n), size=11, weight=700, fill=t['badge_text'], anchor='middle')

    def icon(kind, x, y, color=None):
        """16x16 line glyphs drawn from simple shapes; (x, y) is the top-left."""
        c = color or t['fg']
        g = f'<g transform="translate({x} {y})" fill="none" stroke="{c}" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">'
        if kind == 'computer':
            body = ('<rect x="1" y="1.5" width="14" height="9.5" rx="1.75"/>'
                    '<path d="M8 11v3M5 14.5h6"/>')
        elif kind == 'server':
            body = ('<rect x="1.5" y="1.5" width="13" height="5.5" rx="1.5"/>'
                    '<rect x="1.5" y="9" width="13" height="5.5" rx="1.5"/>'
                    f'<circle cx="4.5" cy="4.25" r="0.6" fill="{c}"/>'
                    f'<circle cx="4.5" cy="11.75" r="0.6" fill="{c}"/>')
        elif kind == 'chat':
            body = '<path d="M3.5 2h9a2 2 0 0 1 2 2v6a2 2 0 0 1-2 2H8l-3.5 2.75V12h-1a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2z"/>'
        elif kind == 'agents':
            body = (f'<rect x="4.5" y="1.5" width="10" height="9" rx="2"/>'
                    f'<rect x="1.5" y="5.5" width="10" height="9" rx="2" fill="{t["card"]}"/>')
        elif kind == 'clock':
            body = '<circle cx="8" cy="8" r="6.5"/><path d="M8 4.5V8l2.5 1.5"/>'
        elif kind == 'flow':
            body = ('<circle cx="3.5" cy="3.5" r="2"/><circle cx="12.5" cy="12.5" r="2"/>'
                    '<path d="M5.5 3.5h4.5a2.5 2.5 0 0 1 2.5 2.5v4.5"/>')
        elif kind == 'folder':
            body = '<path d="M1.5 4.25A1.75 1.75 0 0 1 3.25 2.5h2.9l1.6 2h5a1.75 1.75 0 0 1 1.75 1.75v6A1.75 1.75 0 0 1 12.75 14H3.25A1.75 1.75 0 0 1 1.5 12.25z"/>'
        elif kind == 'terminal':
            body = '<rect x="1" y="2" width="14" height="12" rx="2"/><path d="M4.5 6l2.5 2-2.5 2M8.75 10.5h3"/>'
        elif kind == 'pin':
            body = '<path d="M6 1.5h4M7 1.5v4L4.5 9h7L9 5.5v-4M8 9v5.5"/>'
        a(g + body + '</g>')

    # ---- Geometry -------------------------------------------------------
    PH_X, PH_Y, PH_W, PH_H = 8, 98, 136, 304          # phone
    PX, PY, PW, PHh = 284, 20, 664, 424                # Mac panel
    SV_X, SV_W = 300, 88                               # T3 server column
    IN_X, IN_W = 424, 200                              # Inbox column
    AG_X, AG_W = 744, 188                              # background agents column
    ROW_A_Y, ROW_A_H = 72, 80
    ROW_B_Y, ROW_B_H = 200, 100
    ROW_C_Y, ROW_C_H = 348, 72
    LANE_UP, LANE_DN = 228, 272
    HOST_Y, HOST_H = 488, 60

    a(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
      f'role="img" aria-labelledby="title desc" font-family="{SANS}">')
    a('<title id="title">How personal-agent-t3code works</title>')
    a('<desc id="desc">Your phone runs the T3 mobile app and reaches the T3 server on an always-on Mac '
      'by pairing or T3 Connect. A message goes through the T3 server to the Inbox thread, whose front model '
      'and rules either answer it or dispatch a background agent with delegate_task; the agent\'s completion '
      'wakes the thread and the result comes back in the same thread. The Inbox reads the Inbox workspace '
      '(MEMORY.md and knowledge/ in git) every turn and commits it after every turn. pa jobs (health sweep, '
      'daily brief, card relay, without a model) send findings, the brief and card taps to the Inbox, and T3 '
      'workflows send checkpoints that need you. Background agents can run on an optional linked Linux or GPU '
      'host through an environment link.</desc>')
    a('<defs>')
    for name, col in (('arrow-line', t['line']), ('arrow-primary', t['primary'])):
        a(f'<marker id="{name}" viewBox="0 0 8 8" refX="7.5" refY="4" markerWidth="8" markerHeight="8" '
          f'markerUnits="userSpaceOnUse" orient="auto"><path d="M0 0.75L8 4L0 7.25L1.75 4z" fill="{col}"/></marker>')
    a('</defs>')

    # ---- Phone ------------------------------------------------------------
    rect(PH_X, PH_Y, PH_W, PH_H, 26, fill=t['phone_bg'], stroke=t['phone_stroke'], sw=1.5)
    rect(PH_X + 50, PH_Y + 10, 44, 12, 6, fill=t['island'])
    icon('pin', PH_X + 32, PH_Y + 35, color=t['muted'])
    text(PH_X + 74, PH_Y + 47, 'PA Inbox', size=12, weight=600, anchor='middle')
    a(f'<line x1="{PH_X + 1}" y1="{PH_Y + 60}" x2="{PH_X + PH_W - 1}" y2="{PH_Y + 60}" stroke="{t["card_stroke"]}"/>')
    rect(PH_X + 32, PH_Y + 74, 94, 38, 12, fill=t['bubble'])
    text(PH_X + 42, PH_Y + 89, 'Fix the failing', size=11)
    text(PH_X + 42, PH_Y + 104, 'web-app tests.', size=11)
    text(PH_X + 12, PH_Y + 134, 'Started a background', size=11)
    text(PH_X + 12, PH_Y + 149, 'agent on web-app.', size=11)
    text(PH_X + PH_W / 2, PH_Y + 178, '12 min later', size=10, fill=t['muted'], anchor='middle')
    text(PH_X + 12, PH_Y + 204, 'Fixed on a branch;', size=11)
    text(PH_X + 12, PH_Y + 219, 'all 214 tests pass.', size=11)
    rect(PH_X + 10, PH_Y + PH_H - 44, PH_W - 20, 28, 14, fill='none', stroke=t['phone_stroke'])
    text(PH_X + 24, PH_Y + PH_H - 26, 'Message', size=10.5, fill=t['muted'])
    text(PH_X + PH_W / 2, PH_Y + PH_H + 26, 'Your phone', size=14, weight=600, anchor='middle')
    text(PH_X + PH_W / 2, PH_Y + PH_H + 44, 'T3 mobile app', size=12.5, fill=t['muted'], anchor='middle')

    # ---- Mac panel --------------------------------------------------------
    rect(PX, PY, PW, PHh, 16, fill=t['panel'], stroke=t['panel_stroke'])
    icon('computer', PX + 18, PY + 16)
    text(PX + 42, PY + 29, 'Always-on Mac', size=15, weight=600)

    def card(x, y, w, h, hero=False):
        if hero:
            rect(x, y, w, h, 12, fill=t['hero_fill'], stroke=t['primary'], sw=1.5)
        else:
            rect(x, y, w, h, 12, fill=t['card'], stroke=t['card_stroke'])

    # Row A: machine senders
    PJ_X, PJ_W = 300, 214
    WF_X, WF_W = 534, 214
    card(PJ_X, ROW_A_Y, PJ_W, ROW_A_H)
    icon('clock', PJ_X + 14, ROW_A_Y + 14)
    text(PJ_X + 38, ROW_A_Y + 27, 'pa jobs', size=14, weight=600)
    text(PJ_X + PJ_W - 14, ROW_A_Y + 27, 'no model', size=12, fill=t['muted'], anchor='end')
    text(PJ_X + 14, ROW_A_Y + 50, 'health sweep, daily brief', fill=t['muted'])
    text(PJ_X + 14, ROW_A_Y + 67, 'and card relay', fill=t['muted'])

    card(WF_X, ROW_A_Y, WF_W, ROW_A_H)
    icon('flow', WF_X + 14, ROW_A_Y + 14)
    text(WF_X + 38, ROW_A_Y + 27, 'T3 workflows', size=14, weight=600)
    text(WF_X + 14, ROW_A_Y + 50, 'runs with durable waits', fill=t['muted'])
    text(WF_X + 14, ROW_A_Y + 67, 'pa-ask, relay-toy, yours', size=12, fill=t['muted'], mono=True)

    # Row B: T3 server, Inbox thread, background agents
    card(SV_X, ROW_B_Y, SV_W, ROW_B_H)
    icon('server', SV_X + SV_W / 2 - 8, ROW_B_Y + 30)
    text(SV_X + SV_W / 2, ROW_B_Y + 68, 'T3 server', size=14, weight=600, anchor='middle')

    card(IN_X, ROW_B_Y, IN_W, ROW_B_H, hero=True)
    icon('chat', IN_X + 14, ROW_B_Y + 14, color=t['primary_text'])
    text(IN_X + 38, ROW_B_Y + 27, 'Inbox thread', size=15, weight=600)
    text(IN_X + 14, ROW_B_Y + 50, 'front model + rules', fill=t['muted'])
    badge(IN_X + 22.5, ROW_B_Y + 76, 2)
    text(IN_X + 38, ROW_B_Y + 80.5, 'answer or dispatch', weight=600, fill=t['primary_text'])

    # A small stack under the agents card says "several at once".
    rect(AG_X + 16, ROW_B_Y + 12, AG_W - 32, ROW_B_H, 12, fill=t['stack2'], stroke=t['card_stroke'])
    rect(AG_X + 8, ROW_B_Y + 6, AG_W - 16, ROW_B_H, 12, fill=t['stack1'], stroke=t['card_stroke'])
    card(AG_X, ROW_B_Y, AG_W, ROW_B_H)
    icon('agents', AG_X + 14, ROW_B_Y + 14)
    text(AG_X + 38, ROW_B_Y + 27, 'Background agents', size=14, weight=600)
    text(AG_X + 14, ROW_B_Y + 50, 'delegate_task, async', size=12, fill=t['muted'], mono=True)
    text(AG_X + 14, ROW_B_Y + 70, 'own branch or worktree', fill=t['muted'])

    # Row C: Inbox workspace in git
    WS_X, WS_W = 404, 240
    card(WS_X, ROW_C_Y, WS_W, ROW_C_H)
    icon('folder', WS_X + 14, ROW_C_Y + 14)
    text(WS_X + 38, ROW_C_Y + 27, 'Inbox workspace in git', size=14, weight=600)
    text(WS_X + 14, ROW_C_Y + 52, 'MEMORY.md, knowledge/', size=12, fill=t['muted'], mono=True)

    # ---- Linked host (outside the Mac) -----------------------------------
    rect(AG_X, HOST_Y, AG_W, HOST_H, 12, fill='none', stroke=t['line'], dash='4 4')
    icon('terminal', AG_X + 14, HOST_Y + 12)
    text(AG_X + 38, HOST_Y + 25, 'Linked host', size=14, weight=600)
    text(AG_X + AG_W - 14, HOST_Y + 25, 'optional', size=12, fill=t['muted'], anchor='end')
    text(AG_X + 14, HOST_Y + 46, 'Linux or GPU server', fill=t['muted'])

    # ---- Arrows -----------------------------------------------------------
    gap = 2
    # Main loop, upper lane: message in, then dispatch.
    arrow(PH_X + PH_W + gap, LANE_UP, SV_X - gap, LANE_UP, 'primary', 1.75)
    arrow(SV_X + SV_W + gap, LANE_UP, IN_X - gap, LANE_UP, 'primary', 1.75)
    arrow(IN_X + IN_W + gap, LANE_UP, AG_X - gap, LANE_UP, 'primary', 1.75)
    # Main loop, lower lane: completion wakes the thread, result back.
    arrow(AG_X - gap, LANE_DN, IN_X + IN_W + gap, LANE_DN, 'primary', 1.75)
    arrow(IN_X - gap, LANE_DN, SV_X + SV_W + gap, LANE_DN, 'primary', 1.75)
    arrow(SV_X - gap, LANE_DN, PH_X + PH_W + gap, LANE_DN, 'primary', 1.75)

    gx = (PH_X + PH_W + SV_X) / 2  # center of the phone-to-server gap
    badge(gx - 45 + 8.5, LANE_UP - 17, 1)
    text(gx - 45 + 21, LANE_UP - 12.5, 'message in', weight=600, fill=t['primary_text'])
    text(gx, LANE_UP + 19, 'pairing or', size=11.5, fill=t['label'], anchor='middle')
    text(gx, LANE_UP + 33, 'T3 Connect', size=11.5, fill=t['label'], anchor='middle')
    badge(gx - 64 + 8.5, LANE_DN + 20, 3)
    text(gx - 64 + 21, LANE_DN + 24.5, 'result back in', weight=600, fill=t['primary_text'])
    text(gx - 64 + 21, LANE_DN + 40, 'the same thread', weight=600, fill=t['primary_text'])

    ax = (IN_X + IN_W + AG_X) / 2  # center of the Inbox-to-agents gap
    text(ax, LANE_UP - 10, 'dispatch', weight=600, fill=t['primary_text'], anchor='middle')
    text(ax, LANE_DN + 20, 'completion wakes', weight=600, fill=t['primary_text'], anchor='middle')
    text(ax, LANE_DN + 35, 'the thread', weight=600, fill=t['primary_text'], anchor='middle')

    # Machine senders into the Inbox.
    L1, L2 = IN_X + 50, IN_X + 150
    arrow(L1, ROW_A_Y + ROW_A_H + gap, L1, ROW_B_Y - gap)
    text(L1 - 8, 181, 'findings, brief, card taps', fill=t['label'], anchor='end')
    arrow(L2, ROW_A_Y + ROW_A_H + gap, L2, ROW_B_Y - gap)
    text(L2 + 8, 181, 'checkpoints that need you', fill=t['label'])

    # Memory: read every turn, commit after every turn.
    arrow(L1, ROW_C_Y - gap, L1, ROW_B_Y + ROW_B_H + gap)
    text(L1 - 8, 329, 'read every turn', fill=t['label'], anchor='end')
    arrow(L2, ROW_B_Y + ROW_B_H + gap, L2, ROW_C_Y - gap)
    text(L2 + 8, 329, 'commit after every turn', fill=t['label'])

    # Environment link to the optional linked host.
    hx = AG_X + AG_W / 2
    arrow(hx, ROW_B_Y + ROW_B_H + 12 + gap, hx, HOST_Y - gap, dash='4 4')
    text(hx - 8, 471, 'environment link', fill=t['label'], anchor='end')

    a('</svg>')
    return '\n'.join(out) + '\n'


if __name__ == '__main__':
    outdir = sys.argv[1]
    for name, theme in THEMES.items():
        with open(f'{outdir}/architecture-{name}.svg', 'w') as f:
            f.write(build(theme))
