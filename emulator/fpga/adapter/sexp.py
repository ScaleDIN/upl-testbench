"""KiCad's file format: nested lists. Strings that need quotes are kept with their quotes."""
import re


def parse(t):
    st = [[]]
    for m in re.finditer(r'"(?:[^"\\]|\\.)*"|[()]|[^\s()]+', t):
        x = m.group()
        if x == "(": st.append([])
        elif x == ")": y = st.pop(); st[-1].append(y)
        else: st[-1].append(x)
    return st[0][0]


def dump(x, d=0):
    if not isinstance(x, list): return str(x)
    if not any(isinstance(y, list) for y in x): return "(" + " ".join(map(str, x)) + ")"
    out = "("
    for i, y in enumerate(x): out += ("\n" + "\t" * (d + 1) if isinstance(y, list) else " " if i else "") + dump(y, d + 1)
    return out + "\n" + "\t" * d + ")"


def get(l, k): return [x for x in l if isinstance(x, list) and x and x[0] == k]
def q(s): return '"%s"' % str(s).replace("\\", "\\\\").replace('"', '\\"')
def un(s): return s[1:-1] if s[:1] == '"' else s
