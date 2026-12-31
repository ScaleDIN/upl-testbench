// Routes the adapter board: two signal layers, 0.1 mm grid, all nets at once with rising prices for sharing a place
// (PathFinder). GND, +5V and +5V_PI only get a via beside each SMD pad, down to their inner plane.
//   router pads.txt tracks.txt
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <map>
#include <queue>
#include <string>
#include <vector>
using namespace std;
const double G = 0.1, BW = 145, BH = 173, TW = 0.2, CL = 0.21, VD = 0.6;      // grid, board, track, clearance, via
const int NX = 1451, NY = 1731, N = NX * NY;
struct Pad { string ref, num, net; double x, y, w, h; int th, np, round; int id; };
struct Item { int l, x, y; };
vector<Pad> P; map<string, int> ids; vector<string> names;
vector<int> padT[2], padV; vector<uint8_t> occT[2], occV; vector<float> hist[2]; vector<int> mark[3]; int stampNo = 0;
int at(int x, int y) { return y * NX + x; }
void own(vector<int> &a, int c, int id) { a[c] = a[c] == 0 || a[c] == id ? id : -1; }     // 0 free, n only net n, -1 nobody
void block(vector<int> &a, const Pad &p, double r, int id) {
    for (int y = max(0, int((p.y - p.h / 2 - r) / G)); y <= min(NY - 1, int((p.y + p.h / 2 + r) / G) + 1); y++) for (int x = max(0, int((p.x - p.w / 2 - r) / G)); x <= min(NX - 1, int((p.x + p.w / 2 + r) / G) + 1); x++) {
        double dx = fabs(x * G - p.x), dy = fabs(y * G - p.y), d = p.round ? hypot(dx, dy) - p.w / 2 : hypot(max(0., dx - p.w / 2), max(0., dy - p.h / 2)); if (d < r - 1e-6) own(a, at(x, y), id); }
}
struct Net { int id; string name; vector<int> pads; vector<vector<Item>> paths; bool plane; vector<int> cT[2], cV; };
void disc(int c, double r, vector<int> &out, int m) { int R = int(r / G + .999), X = c % NX, Y = c / NX; for (int y = max(0, Y - R); y <= min(NY - 1, Y + R); y++) for (int x = max(0, X - R); x <= min(NX - 1, X + R); x++) if (hypot(x - X, y - Y) * G < r - 1e-6 && mark[m][at(x, y)] != stampNo) { mark[m][at(x, y)] = stampNo; out.push_back(at(x, y)); } }
void stamp(Net &n) {
    stampNo++; for (int l = 0; l < 2; l++) n.cT[l].clear(); n.cV.clear();
    for (auto &p : n.paths) for (size_t i = 0; i < p.size(); i++) { int c = at(p[i].x, p[i].y); disc(c, TW + CL, n.cT[p[i].l], p[i].l); disc(c, VD / 2 + CL + TW / 2, n.cV, 2);
        if (i && p[i].l != p[i - 1].l) { for (int l = 0; l < 2; l++) disc(c, VD / 2 + CL + TW / 2, n.cT[l], l); } }
    stampNo++; vector<int> v; for (auto &p : n.paths) for (size_t i = 1; i < p.size(); i++) if (p[i].l != p[i - 1].l) disc(at(p[i].x, p[i].y), VD + CL, v, 2);
    n.cV.insert(n.cV.end(), v.begin(), v.end()); sort(n.cV.begin(), n.cV.end()); n.cV.erase(unique(n.cV.begin(), n.cV.end()), n.cV.end());
    for (int l = 0; l < 2; l++) for (int c : n.cT[l]) occT[l][c]++; for (int c : n.cV) occV[c]++;
}
void unstamp(Net &n) { for (int l = 0; l < 2; l++) for (int c : n.cT[l]) occT[l][c]--; for (int c : n.cV) occV[c]--; n.paths.clear(); for (int l = 0; l < 2; l++) n.cT[l].clear(); n.cV.clear(); }
vector<float> dist; vector<int> from, seen; int run = 0;
double pf = 0.5; int planeOf;              // 0 GND, 1 +5V, 2 +5V_PI (right of x = 57, above y = 84; must agree with make_pcb.py)
bool planeHere(double x, double y) { bool pi = (x > 57 && y < 84) || (x > 62 && y < 18), edge = (x > 55 && x < 58 && y < 85.5 && y > 16) || (y > 82.6 && y < 85.4 && x > 55) || (x > 60 && x < 63 && y < 19); if (!planeOf) return x > 1 && x < 144; return !edge && pi == (planeOf == 2); }
bool freeT(int l, int c, int id) { int o = padT[l][c]; return o == 0 || o == id; }
bool freeV(int c, int id) { int o = padV[c]; return o == 0 || o == id; }
bool search(Net &n, vector<Item> &src, const vector<char> *goal[2], int gx1, int gy1, int gx2, int gy2, vector<Item> &path) {
    typedef pair<float, int> Q; priority_queue<Q, vector<Q>, greater<Q>> q; run++;
    auto h = [&](int c) { if (n.plane) return 0.f; int x = c % NX, y = c / NX; float dx = max(0, max(gx1 - x, x - gx2)), dy = max(0, max(gy1 - y, y - gy2)); return max(dx, dy) + 0.41f * min(dx, dy); };
    auto push = [&](int s, float d, int f) { if (seen[s] == run && dist[s] <= d) return; seen[s] = run; dist[s] = d; from[s] = f; q.push({d + h(s % N), s}); };
    for (auto &i : src) push(i.l * N + at(i.x, i.y), 0, -1);
    static const int DX[8] = {1, -1, 0, 0, 1, 1, -1, -1}, DY[8] = {0, 0, 1, -1, 1, -1, 1, -1};
    while (!q.empty()) {
        auto [f, s] = q.top(); q.pop(); int l = s / N, c = s % N; float d = dist[s]; if (f > d + h(c) + 1e-3) continue;
        bool done = n.plane ? (from[s] >= 0 && from[s] / N != l) : (*goal[l])[c];
        if (done) { for (int k = s; k >= 0; k = from[k]) path.push_back({k / N, (k % N) % NX, (k % N) / NX}); reverse(path.begin(), path.end()); return true; }
        int x = c % NX, y = c / NX;
        for (int k = 0; k < 8; k++) { int X = x + DX[k], Y = y + DY[k]; if (X < 5 || Y < 5 || X > NX - 6 || Y > NY - 6) continue; int e = at(X, Y); if (!freeT(l, e, n.id)) continue;
            float step = k < 4 ? 1 : 1.414f; if (l == 0 ? DX[k] == 0 : DY[k] == 0) step *= 1.35f; push(l * N + e, d + step * (1 + hist[l][e]) + step * pf * occT[l][e], s); }
        int o = 1 - l; if (freeV(c, n.id) && freeT(o, c, n.id) && (!n.plane || planeHere(x * G, y * G))) push(o * N + c, d + (n.plane ? 3 : 14) + 8 * pf * occV[c] + 4 * (hist[0][c] + hist[1][c]), s);
    }
    return false;
}
int main(int ac, char **av) {
    FILE *f = fopen(av[1], "r"); char a[64], b[64], n[128]; Pad p; while (fscanf(f, "%63s %63s %127s %lf %lf %lf %lf %d %d %d", a, b, n, &p.x, &p.y, &p.w, &p.h, &p.th, &p.np, &p.round) == 10) { p.ref = a; p.num = b; p.net = n; if (!ids.count(p.net)) { names.push_back(p.net); ids[p.net] = names.size(); } p.id = p.net == "-" ? -1 : ids[p.net]; P.push_back(p); } fclose(f);
    for (int l = 0; l < 2; l++) { padT[l].assign(N, 0); occT[l].assign(N, 0); hist[l].assign(N, 0); } padV.assign(N, 0); occV.assign(N, 0); for (auto &m : mark) m.assign(N, 0); dist.assign(2 * N, 0); from.assign(2 * N, 0); seen.assign(2 * N, 0);
    for (auto &p : P) { double extra = p.ref == "CUT" ? 0.35 : p.np ? (p.w > 3.9 ? 3.2 : 2.0) : 0; int id = p.np ? -1 : p.id;       // room for screw heads and spacers
        for (int l = 0; l < 2; l++) if (l == 0 || p.th) block(padT[l], p, TW / 2 + CL + extra, id); block(padV, p, VD / 2 + CL + extra, id);
        if (!p.np) block(padV, p, p.th ? 0.45 : 0.32, -1); }                                                  // no via in or touching a pad
    map<int, Net> nets; for (size_t i = 0; i < P.size(); i++) if (P[i].id > 0 && P[i].net.compare(0, 11, "unconnected")) { auto &t = nets[P[i].id]; t.id = P[i].id; t.name = P[i].net; t.pads.push_back(i); }
    vector<Net *> L; for (auto &k : nets) { Net &t = k.second; t.plane = t.name == "GND" || t.name == "+5V" || t.name == "+5V_PI"; if (t.pads.size() > 1) L.push_back(&t); }
    auto span = [&](Net *t) { double x1 = 1e9, x2 = -1e9, y1 = 1e9, y2 = -1e9; for (int i : t->pads) x1 = min(x1, P[i].x), x2 = max(x2, P[i].x), y1 = min(y1, P[i].y), y2 = max(y2, P[i].y); return x2 - x1 + y2 - y1; };
    sort(L.begin(), L.end(), [&](Net *a, Net *b) { return a->plane != b->plane ? a->plane : span(a) < span(b); });
    vector<char> goalv[2]; goalv[0].assign(N, 0); goalv[1].assign(N, 0); const vector<char> *goal[2] = {&goalv[0], &goalv[1]}; int fails = 0;
    auto cells = [&](int i) { vector<Item> o; auto &p = P[i]; int X = lround(p.x / G), Y = lround(p.y / G); o.push_back({0, X, Y}); if (p.th) o.push_back({1, X, Y}); return o; };
    auto ownVias = [&](int i) { int n = 0; for (auto &p : P) n += p.th && !p.np && p.ref == P[i].ref && p.num == P[i].num; return n > 2; };     // the footprint brings its own (make_fp.py)
    auto route = [&](Net &t) { vector<int> left = t.pads;
        if (t.plane) { planeOf = t.name == "+5V_PI" ? 2 : t.name == "+5V" ? 1 : 0; for (int i : left) if (!P[i].th && !ownVias(i)) { vector<Item> s = cells(i), path; if (search(t, s, goal, 0, 0, 0, 0, path)) t.paths.push_back(path); else { fails++; printf("no plane via for %s.%s\n", P[i].ref.c_str(), P[i].num.c_str()); } } return; }
        vector<Item> tree = cells(left[0]); double cx = P[left[0]].x, cy = P[left[0]].y; left.erase(left.begin());
        while (left.size()) { int bi = 0; double bd = 1e9; for (size_t k = 0; k < left.size(); k++) for (auto &q : tree) { double d = fabs(q.x * G - P[left[k]].x) + fabs(q.y * G - P[left[k]].y); if (d < bd) bd = d, bi = k; }
            int i = left[bi]; left.erase(left.begin() + bi); auto g = cells(i); for (auto &q : g) goalv[q.l][at(q.x, q.y)] = 1; vector<Item> path; bool ok = search(t, tree, goal, g[0].x, g[0].y, g[0].x, g[0].y, path); for (auto &q : g) goalv[q.l][at(q.x, q.y)] = 0;
            if (!ok) { fails++; printf("no way for %s to %s.%s\n", t.name.c_str(), P[i].ref.c_str(), P[i].num.c_str()); } else { t.paths.push_back(path); tree.insert(tree.end(), path.begin(), path.end()); for (auto &q : g) tree.push_back(q); } } };
    int it = 0; vector<int> hot; for (; it < 100; it++) { fails = 0; int again = 0; bool wide = it >= 20 && it % 8 == 0; if (wide) pf = 3;     // stuck: take up the neighbours too
        for (Net *t : L) { bool bad = it == 0; if (!bad) { for (auto &p : t->paths) { for (size_t i = 0; i < p.size() && !bad; i++) { int c = at(p[i].x, p[i].y); if (occT[p[i].l][c] > 1) bad = true; if (i && p[i].l != p[i - 1].l && occV[c] > 1) bad = true; } } } if (!bad && wide) for (auto &p : t->paths) for (auto &i : p) for (int h : hot) if (abs(i.x - h % NX) < 25 && abs(i.y - h / NX) < 25) { bad = true; goto near; }
            near: if (!bad) continue; again++; if (it) unstamp(*t); route(*t); stamp(*t); }
        long over = 0; hot.clear(); for (Net *t : L) for (auto &p : t->paths) for (size_t i = 0; i < p.size(); i++) { int c = at(p[i].x, p[i].y); bool v = i && p[i].l != p[i - 1].l && occV[c] > 1; if (occT[p[i].l][c] > 1 || v) { over++; if (hot.empty() || abs(hot.back() % NX - c % NX) + abs(hot.back() / NX - c / NX) > 8) hot.push_back(c); hist[p[i].l][c] += 0.4f; if (v) hist[1 - p[i].l][c] += 0.4f; } }
        printf("round %d: %d nets routed, %ld places shared, %d impossible\n", it, again, over, fails); fflush(stdout); pf = min(pf * 1.5, 60.); if (!over) break; }
    f = fopen(av[2], "w"); double len = 0; int vias = 0; for (Net *t : L) for (auto &p : t->paths) { size_t i = 0; while (i + 1 < p.size()) { if (p[i + 1].l != p[i].l) { fprintf(f, "V %s %.3f %.3f\n", t->name.c_str(), p[i].x * G, p[i].y * G); vias++; i++; continue; }
        size_t j = i + 1; int dx = p[j].x - p[i].x, dy = p[j].y - p[i].y; while (j + 1 < p.size() && p[j + 1].l == p[j].l && p[j + 1].x - p[j].x == dx && p[j + 1].y - p[j].y == dy) j++; fprintf(f, "T %s %d %.3f %.3f %.3f %.3f\n", t->name.c_str(), p[i].l, p[i].x * G, p[i].y * G, p[j].x * G, p[j].y * G); len += hypot(p[j].x - p[i].x, p[j].y - p[i].y) * G; i = j; } }
    fclose(f); printf("%zu nets, %.0f mm of track, %d vias\n", L.size(), len, vias);
}
