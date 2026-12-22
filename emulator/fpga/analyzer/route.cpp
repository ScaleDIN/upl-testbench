// The adapter's router (../adapter/router.cpp) for small boards with 2 to 6 layers and copper that is already there.
//   route pads.txt tracks.txt WIDTH HEIGHT LAYERS TRACK VIA GAP      mm; 0.1 mm grid
// pads.txt: ref pin net x y w h layers(bits) drilled round. All pieces of one net are joined; ref "lane" and "via" are copper made before.
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <map>
#include <queue>
#include <string>
#include <vector>
using namespace std;
const double G = 0.1; double BW, BH, TW, VD, CL; int NX, NY, N, L;
struct Pad { string ref, net; double x, y, w, h; int layers, th, round, id; }; struct Item { int l, x, y; };
vector<Pad> P; vector<vector<int>> padT, occT, mark; vector<int> padV, occV; vector<vector<float>> hist; int stampNo = 0;
int at(int x, int y) { return y * NX + x; }
void block(vector<int> &a, const Pad &p, double r, int id) {
    for (int y = max(0, int((p.y - p.h / 2 - r) / G)); y <= min(NY - 1, int((p.y + p.h / 2 + r) / G) + 1); y++) for (int x = max(0, int((p.x - p.w / 2 - r) / G)); x <= min(NX - 1, int((p.x + p.w / 2 + r) / G) + 1); x++) {
        double dx = fabs(x * G - p.x), dy = fabs(y * G - p.y), d = p.round ? hypot(dx, dy) - p.w / 2 : hypot(max(0., dx - p.w / 2), max(0., dy - p.h / 2)); if (d < r - 1e-6) { int &c = a[at(x, y)]; c = c == 0 || c == id ? id : -1; } }
}
struct Net { int id; string name; vector<vector<int>> groups; vector<vector<Item>> paths; vector<vector<int>> cT; vector<int> cV; };
void disc(int c, double r, vector<int> &out, vector<int> &m) { int R = int(r / G + .999), X = c % NX, Y = c / NX; for (int y = max(0, Y - R); y <= min(NY - 1, Y + R); y++) for (int x = max(0, X - R); x <= min(NX - 1, X + R); x++) if (hypot(x - X, y - Y) * G < r - 1e-6 && m[at(x, y)] != stampNo) { m[at(x, y)] = stampNo; out.push_back(at(x, y)); } }
void stamp(Net &n) {
    stampNo++; n.cT.assign(L, {}); n.cV.clear();
    for (auto &p : n.paths) for (size_t i = 0; i < p.size(); i++) { int c = at(p[i].x, p[i].y); disc(c, TW + CL, n.cT[p[i].l], mark[p[i].l]); disc(c, VD / 2 + CL + TW / 2, n.cV, mark[L]); if (i && p[i].l != p[i - 1].l) for (int l = 0; l < L; l++) disc(c, VD / 2 + CL + TW / 2, n.cT[l], mark[l]); }
    stampNo++; vector<int> v; for (auto &p : n.paths) for (size_t i = 1; i < p.size(); i++) if (p[i].l != p[i - 1].l) disc(at(p[i].x, p[i].y), VD + CL, v, mark[L]);
    n.cV.insert(n.cV.end(), v.begin(), v.end()); sort(n.cV.begin(), n.cV.end()); n.cV.erase(unique(n.cV.begin(), n.cV.end()), n.cV.end());
    for (int l = 0; l < L; l++) for (int c : n.cT[l]) occT[l][c]++; for (int c : n.cV) occV[c]++;
}
void unstamp(Net &n) { for (int l = 0; l < L; l++) for (int c : n.cT[l]) occT[l][c]--; for (int c : n.cV) occV[c]--; n.paths.clear(); }
vector<float> dist; vector<int> from, seen; int run_ = 0; double pf = 0.5; vector<char> goal; vector<int> goals;
bool search(Net &n, vector<Item> &src, vector<Item> &path) {
    typedef pair<float, int> Q; priority_queue<Q, vector<Q>, greater<Q>> q; run_++;
    int x1 = NX, x2 = 0, y1 = NY, y2 = 0; for (int s : goals) { int c = s % N; x1 = min(x1, c % NX); x2 = max(x2, c % NX); y1 = min(y1, c / NX); y2 = max(y2, c / NX); }
    auto h = [&](int s) { int c = s % N, x = c % NX, y = c / NX; float dx = max(0, max(x1 - x, x - x2)), dy = max(0, max(y1 - y, y - y2)); return max(dx, dy) + 0.41f * min(dx, dy); };
    auto push = [&](int s, float d, int f) { if (seen[s] == run_ && dist[s] <= d) return; seen[s] = run_; dist[s] = d; from[s] = f; q.push({d + h(s), s}); };
    for (auto &i : src) push(i.l * N + at(i.x, i.y), 0, -1);
    static const int DX[8] = {1, -1, 0, 0, 1, 1, -1, -1}, DY[8] = {0, 0, 1, -1, 1, -1, 1, -1};
    while (!q.empty()) {
        auto [f, s] = q.top(); q.pop(); int l = s / N, c = s % N; float d = dist[s]; if (f > d + h(s) + 1e-2) continue;
        if (goal[s]) { for (int k = s; k >= 0; k = from[k]) path.push_back({k / N, (k % N) % NX, (k % N) / NX}); reverse(path.begin(), path.end()); return true; }
        int x = c % NX, y = c / NX;
        for (int k = 0; k < 8; k++) { int X = x + DX[k], Y = y + DY[k]; if (X < 6 || Y < 6 || X > NX - 7 || Y > NY - 7) continue; int e = at(X, Y), o = padT[l][e]; if (o && o != n.id) continue; float step = k < 4 ? 1 : 1.414f; if ((l == 1 || l == 2) && DX[k] == 0) step *= 1.5f; /* two inner layers mostly for lengthways tracks */  push(l * N + e, d + step * (1 + hist[l][e]) + step * pf * occT[l][e], s); }
        if (padV[c] == 0 || padV[c] == n.id) for (int o = 0; o < L; o++) if (o != l && (!padT[o][c] || padT[o][c] == n.id)) push(o * N + c, d + 10 + 8 * pf * occV[c] + 4 * hist[L][c], s);
    }
    return false;
}
int main(int ac, char **av) {
    BW = atof(av[3]); BH = atof(av[4]); L = atoi(av[5]); TW = atof(av[6]); VD = atof(av[7]); CL = atof(av[8]) + 0.01; NX = lround(BW / G) + 1; NY = lround(BH / G) + 1; N = NX * NY;
    FILE *f = fopen(av[1], "r"); char a[64], b[64], n[128]; Pad p; map<string, int> ids; while (fscanf(f, "%63s %63s %127s %lf %lf %lf %lf %d %d %d", a, b, n, &p.x, &p.y, &p.w, &p.h, &p.layers, &p.th, &p.round) == 10) { p.ref = a; p.net = n; if (!ids.count(p.net)) { int k = ids.size() + 1; ids[p.net] = k; } p.id = p.net == "-" ? -1 : ids[p.net]; P.push_back(p); } fclose(f);
    padT.assign(L, vector<int>(N, 0)); occT = padT; mark.assign(L + 1, vector<int>(N, 0)); padV.assign(N, 0); occV = padV; hist.assign(L + 1, vector<float>(N, 0)); dist.assign(L * N, 0); from.assign(L * N, 0); seen = from; goal.assign(L * N, 0);
    for (auto &p : P) { double extra = p.th && p.id < 0 && p.w > 2.5 ? 1.5 : p.net == "-15V" || p.net == "-5V" || p.net == "+12V" ? 0.2 : 0; for (int l = 0; l < L; l++) if (p.layers >> l & 1) block(padT[l], p, TW / 2 + CL + extra, p.id); block(padV, p, VD / 2 + CL + extra, p.id); if (p.ref != "lane") block(padV, p, p.th ? VD / 2 + 0.26 : VD / 2 + 0.03, -1); }     // no via in a pad
    auto cells = [&](int i) { vector<Item> o; auto &p = P[i]; for (int l = 0; l < L; l++) if (p.layers >> l & 1) { double m = p.ref == "lane" ? 0.08 : 0; int X = lround(p.x / G), Y = lround(p.y / G); o.push_back({l, X, Y}); if (p.ref == "lane") for (int y = ceil((p.y - p.h / 2 + p.w / 2) / G); y * G <= p.y + p.h / 2 - p.w / 2; y++) o.push_back({l, X, y}); } return o; };
    map<int, Net> nets; vector<vector<Item>> cell(P.size()); for (size_t i = 0; i < P.size(); i++) cell[i] = cells(i);
    for (auto &k : ids) { if (k.first == "-" || !k.first.compare(0, 11, "unconnected")) continue; Net t; t.id = k.second; t.name = k.first; vector<int> m; for (size_t i = 0; i < P.size(); i++) if (P[i].id == t.id) m.push_back(i);
        vector<int> g(m.size()); for (size_t i = 0; i < m.size(); i++) g[i] = i;                 // pieces that touch are one group
        auto touch = [&](Pad &u, Pad &v) { return (u.layers & v.layers) && fabs(u.x - v.x) < (u.w + v.w) / 2 && fabs(u.y - v.y) < (u.h + v.h) / 2; };
        for (size_t i = 0; i < m.size(); i++) for (size_t j = 0; j < i; j++) if (g[i] != g[j] && touch(P[m[i]], P[m[j]])) { int o = g[i], w = g[j]; for (int &x : g) if (x == o) x = w; }
        map<int, vector<int>> by; for (size_t i = 0; i < m.size(); i++) by[g[i]].push_back(m[i]); for (auto &x : by) t.groups.push_back(x.second); if (t.groups.size() > 1) nets[t.id] = t; }
    vector<Net *> O; for (auto &k : nets) O.push_back(&k.second); sort(O.begin(), O.end(), [](Net *a, Net *b) { return a->groups.size() < b->groups.size(); }); int fails = 0;
    auto add = [&](vector<Item> &t, vector<int> &g) { for (int i : g) t.insert(t.end(), cell[i].begin(), cell[i].end()); };
    auto route = [&](Net &t) { vector<vector<int>> left = t.groups; vector<Item> tree; add(tree, left[0]); left.erase(left.begin());
        while (left.size()) { for (auto &g : left) for (int i : g) for (auto &q : cell[i]) goal[q.l * N + at(q.x, q.y)] = 1, goals.push_back(q.l * N + at(q.x, q.y)); vector<Item> path; bool ok = search(t, tree, path); for (auto &g : left) for (int i : g) for (auto &q : cell[i]) goal[q.l * N + at(q.x, q.y)] = 0; goals.clear();
            if (!ok) { fails++; printf("no way for %s\n", t.name.c_str()); return; } auto e = path.back(); t.paths.push_back(path); tree.insert(tree.end(), path.begin(), path.end());
            for (size_t k = 0; k < left.size(); k++) { bool hit = false; for (int i : left[k]) for (auto &q : cell[i]) if (q.l == e.l && q.x == e.x && q.y == e.y) hit = true; if (hit) { add(tree, left[k]); left.erase(left.begin() + k); break; } } } };
    double pfmax = getenv("PFMAX") ? atof(getenv("PFMAX")) : 25; float hinc = getenv("HINC") ? atof(getenv("HINC")) : 6;        // found by trying; others leave conflicts on the riser
    long shared = 1; for (int it = 0; it < 150; it++) { fails = 0; int again = 0; auto bad = [&](Item &q, bool v) { int c = at(q.x, q.y); return occT[q.l][c] > 1 || (v && occV[c] > 1); };
        for (Net *t : O) { bool b = it == 0; for (auto &p : t->paths) for (size_t i = 0; i < p.size() && !b; i++) b = bad(p[i], i && p[i].l != p[i - 1].l); if (!b) continue; again++; if (it) unstamp(*t); route(*t); stamp(*t); }
        long over = 0; for (Net *t : O) for (auto &p : t->paths) for (size_t i = 0; i < p.size(); i++) { int c = at(p[i].x, p[i].y); bool v = i && p[i].l != p[i - 1].l; if (occT[p[i].l][c] > 1) over++, hist[p[i].l][c] += hinc; if (v && occV[c] > 1) over++, hist[L][c] += 2 * hinc; }
        if (getenv("WHERE") && it == atoi(getenv("WHERE"))) { map<string, int> h; for (Net *t : O) for (auto &p : t->paths) for (auto &q : p) if (occT[q.l][at(q.x, q.y)] > 1) { h["layer " + to_string(q.l) + " x " + to_string(int(q.x * G / 10) * 10)]++; h["y " + to_string(int(q.y * G))]++; } for (auto &k : h) printf("%s: %d\n", k.first.c_str(), k.second); return 1; }      // debugging
        printf("round %d: %d nets, %ld places shared, %d impossible\n", it, again, over, fails); fflush(stdout); pf = min(pf * 1.3, pfmax); shared = over; if (!over) break; }
    f = fopen(av[2], "w"); double len = 0; int vias = 0; for (Net *t : O) for (auto &p : t->paths) { size_t i = 0; while (i + 1 < p.size()) { if (p[i + 1].l != p[i].l) { fprintf(f, "V %s %.3f %.3f\n", t->name.c_str(), p[i].x * G, p[i].y * G); vias++; i++; continue; }
        size_t j = i + 1; int dx = p[j].x - p[i].x, dy = p[j].y - p[i].y; while (j + 1 < p.size() && p[j + 1].l == p[j].l && p[j + 1].x - p[j].x == dx && p[j + 1].y - p[j].y == dy) j++; fprintf(f, "T %s %d %.3f %.3f %.3f %.3f\n", t->name.c_str(), p[i].l, p[i].x * G, p[i].y * G, p[j].x * G, p[j].y * G); len += hypot(p[j].x - p[i].x, p[j].y - p[i].y) * G; i = j; } }
    fclose(f); printf("%zu nets, %.0f mm of track, %d vias\n", O.size(), len, vias); if (shared) printf("NOT ROUTED: %ld places are still shared\n", shared); return fails || shared;
}
