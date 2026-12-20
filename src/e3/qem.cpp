// Block-local endpoint QEM. Projected faces must remain strictly CCW.
// Input and output use the original vertex indices (no moving locked seams).
#include <algorithm>
#include <array>
#include <cmath>
#include <limits>
#include <queue>
#include <tuple>
#include <vector>

using Face = std::array<int, 3>;
using Point = std::array<double, 3>;

struct Quadric {
    double q[10]{};
    void add_plane(const double p[4], double area) {
        int k = 0;
        for (int i = 0; i < 4; ++i)
            for (int j = i; j < 4; ++j) q[k++] += p[i] * p[j] * area;
    }
    void merge(const Quadric &b) {
        for (int i = 0; i < 10; ++i) q[i] += b.q[i];
    }
    double cost(const Point &v) const {
        auto [x,y,z] = v;
        return x*(q[0]*x + 2*(q[1]*y+q[2]*z+q[3])) +
               y*(q[4]*y + 2*(q[5]*z+q[6])) + z*(q[7]*z+2*q[8])+q[9];
    }
};

struct Vertex {
    Quadric q;
    std::vector<int> incident;
    double area = 0;
    int version = 0;
    bool alive = true;
};

static double cross(const Point &a, const Point &b, const Point &c) {
    return (b[0]-a[0])*(c[1]-a[1]) - (c[0]-a[0])*(b[1]-a[1]);
}

static bool contains(const Face &t, int v) {
    return t[0]==v || t[1]==v || t[2]==v;
}

static Point sub(const Point &a, const Point &b) {
    return {a[0]-b[0], a[1]-b[1], a[2]-b[2]};
}

static Point normal(const Point &a, const Point &b, const Point &c) {
    auto u=sub(b,a), w=sub(c,a);
    return {u[1]*w[2]-u[2]*w[1], u[2]*w[0]-u[0]*w[2], u[0]*w[1]-u[1]*w[0]};
}

static double dot(const Point &u, const Point &w) {
    return u[0]*w[0]+u[1]*w[1]+u[2]*w[2];
}

static double cosine(const Point &u, const Point &w) {
    return std::clamp(dot(u,w)/std::sqrt(dot(u,u)*dot(w,w)), -1., 1.);
}

// Return the signed height error at one fixed XY point, if inside this face.
static bool interpolate(const Point *p, const Face &t, const Point &s, double &error) {
    const auto &x=p[t[0]], &y=p[t[1]], &w=p[t[2]];
    double a=cross(y,w,s), b=cross(w,x,s), c=cross(x,y,s);
    if (std::min({a,b,c})<0) return false;
    error=(a*x[2]+b*y[2]+c*w[2])/(a+b+c)-s[2];
    return true;
}

struct Move { int sample, face; double error; };

// Output segments start at level * nf. counts stores actual, never target, sizes.
extern "C" int simplify(int nv, const Point *p, const unsigned char *locked, int nf,
                        const Face *input, int levels, const int *targets,
                        Face *output, int *counts, const Point *samples, int ns,
                        const unsigned char *partition, int c02) {
    std::vector<Vertex> v(nv);
    std::vector<Face> faces(input, input+nf);
    for (int i=0; i<nf; ++i) {
        const auto [a,b,c] = faces[i];
        double nz = cross(p[a],p[b],p[c]);
        if (nz <= 0) return 1;
        double nx = (p[b][1]-p[a][1])*(p[c][2]-p[a][2]) -
                    (p[c][1]-p[a][1])*(p[b][2]-p[a][2]);
        double ny = (p[b][2]-p[a][2])*(p[c][0]-p[a][0]) -
                    (p[c][2]-p[a][2])*(p[b][0]-p[a][0]);
        double length = std::sqrt(nx*nx + ny*ny + nz*nz);
        double plane[] = {nx/length,ny/length,nz/length,
                          -(nx*p[a][0]+ny*p[a][1]+nz*p[a][2])/length};
        for (int u : faces[i]) {
            v[u].incident.push_back(i);
            v[u].q.add_plane(plane, length/2);
            v[u].area += length/2;
        }
    }

    // Two consecutive samples form one build pair. Keep their source triangles
    // and current signed height errors so a collapse can update both sides.
    std::vector<std::vector<int>> attached(nf);
    std::vector<int> owner(ns, -1);
    std::vector<double> errors(ns);
    for (int j=0; j<ns; ++j) {
        for (int k=0; k<nf; ++k) if (interpolate(p,faces[k],samples[j],errors[j])) {
            attached[k].push_back(j);
            owner[j]=k;
            break;
        }
        if (owner[j]<0) return 5;
    }
    const double inf=std::numeric_limits<double>::infinity();
    std::vector<Move> moves;
    auto paired_cost = [&](int a, int b) {
        moves.clear();
        for (int k:v[a].incident) for (int j:attached[k]) {
            int target=-1;
            double error=0;
            for (int f:v[a].incident) {
                Face t=faces[f];
                if (contains(t,b)) continue;
                std::replace(t.begin(),t.end(),a,b);
                if (interpolate(p,t,samples[j],error)) {target=f; break;}
            }
            if (target<0) return inf;
            moves.push_back({j,target,error});
        }
        double maximum=0;
        for (auto m:moves) {
            double other=errors[m.sample^1];
            for (auto n:moves) if (n.sample==(m.sample^1)) other=n.error;
            maximum=std::max(maximum,std::abs(m.error-other));
        }
        return maximum*maximum;
    };

    // One minimum per source is sufficient. When a face changes we refresh
    // its incident sources and the sources touching the opposite probes.
    using Entry = std::tuple<double,int,int,int>;
    std::priority_queue<Entry,std::vector<Entry>,std::greater<Entry>> heap;
    bool preserve_partition=c02;
    auto refresh = [&](int a) {
        if (locked[a] || !v[a].alive) return;
        ++v[a].version;
        if (preserve_partition && partition[a]) return;
        double best=inf;
        int target=-1;
        double curvature=1;
        if (c02) {
            double angles=0, area=0;
            for (int k:v[a].incident) {
                auto t=faces[k];
                int j=std::find(t.begin(),t.end(),a)-t.begin();
                auto u=sub(p[t[(j+1)%3]],p[a]), w=sub(p[t[(j+2)%3]],p[a]);
                angles+=std::acos(cosine(u,w));
                auto n=normal(p[t[0]],p[t[1]],p[t[2]]);
                area+=std::sqrt(dot(n,n))/2;
            }
            curvature=3*std::abs(2*std::acos(-1.)-angles)/area;
        }
        for (int h:v[a].incident) {
            auto f=faces[h];
            int b=f[(std::find(f.begin(),f.end(),a)-f.begin()+1)%3];
            Quadric q=v[a].q;
            q.merge(v[b].q);
            double cost=std::max(0.,q.cost(p[b]))/(v[a].area+v[b].area);
            if (!c02 && cost>best) continue;
            bool valid=true;
            int removed=0;
            double min_cos=1;
            for (int k:v[a].incident) {
                auto t=faces[k];
                if (contains(t,b)) {++removed; continue;}
                std::replace(t.begin(),t.end(),a,b);
                if (cross(p[t[0]],p[t[1]],p[t[2]])<=0) {valid=false; break;}
                if (c02) {
                    auto old=faces[k];
                    min_cos=std::min(min_cos,cosine(normal(p[old[0]],p[old[1]],p[old[2]]),
                                                   normal(p[t[0]],p[t[1]],p[t[2]])));
                }
            }
            if (!valid || removed!=2) continue;
            if (c02) cost*=curvature*std::acos(min_cos);
            if (ns) cost+=paired_cost(a,b);
            if (cost<best || (cost==best && b<target)) {best=cost; target=b;}
        }
        if (target>=0) heap.emplace(best,a,target,v[a].version);
    };
    int remaining=nf;
    std::vector<int> dirty;
    for (int level=0; level<levels; ++level) {
        // Merge the inner METIS regions after the first snapshot. The common
        // outer block and no-data boundaries remain locked at every level.
        if (level==0 || (level==1 && c02)) {
            preserve_partition=c02 && level==0;
            heap={};
            for (int a=0; a<nv; ++a) refresh(a);
        }
        while (remaining>targets[level] && !heap.empty()) {
            auto [cost,a,b,version]=heap.top();
            heap.pop();
            if (!v[a].alive || v[a].version!=version) continue;
            if (!v[b].alive) return 6;
            dirty.clear();
            if (ns) {
                if (!std::isfinite(paired_cost(a,b))) return 7;
                for (int k:v[a].incident) attached[k].clear();
                for (auto m:moves) {
                    owner[m.sample]=m.face;
                    errors[m.sample]=m.error;
                    attached[m.face].push_back(m.sample);
                }
            }
            for (int k : v[a].incident) {
                auto &t=faces[k];
                dirty.insert(dirty.end(), t.begin(), t.end());
                if (contains(t,b)) {
                    for (int u:t) if (u!=a) {
                        auto &adj=v[u].incident;
                        adj.erase(std::find(adj.begin(),adj.end(),k));
                    }
                    t[0]=-1;
                    --remaining;
                } else {
                    std::replace(t.begin(),t.end(),a,b);
                    v[b].incident.push_back(k);
                }
            }
            v[a].alive=false;
            v[b].q.merge(v[a].q);
            v[b].area+=v[a].area;
            for (int k:v[b].incident)
                dirty.insert(dirty.end(),faces[k].begin(),faces[k].end());
            if (ns) for (auto m:moves) {
                auto &other=faces[owner[m.sample^1]];
                dirty.insert(dirty.end(),other.begin(),other.end());
            }
            std::sort(dirty.begin(),dirty.end());
            auto last=std::unique(dirty.begin(),dirty.end());
            for (auto it=dirty.begin(); it!=last; ++it) refresh(*it);
        }
        int count = 0;
        for (auto t : faces) if (t[0]>=0) output[level*nf + count++] = t;
        if (count != remaining) return 2;
        counts[level] = count;
    }
    return 0;
}

// Rasterize in the original sample lattice. At a shared edge both faces
// interpolate the same height. A missing referenced point is an error.
extern "C" int heights(const Point *p, int nf, const Face *faces, int width, int height,
                       double *z) {
    for (int k=0; k<nf; ++k) {
        auto [i,j,l] = faces[k];
        const Point &a=p[i], &b=p[j], &c=p[l];
        double area = cross(a,b,c);
        if (area <= 0) return 3;
        int x0=std::min({a[0],b[0],c[0]}), x1=std::max({a[0],b[0],c[0]});
        int y0=std::min({a[1],b[1],c[1]}), y1=std::max({a[1],b[1],c[1]});
        if (x0<0 || y0<0 || x1>=width || y1>=height) return 4;
        for (int y=y0; y<=y1; ++y) for (int x=x0; x<=x1; ++x) {
            Point s{double(x),double(y),0};
            double u=cross(b,c,s), v=cross(c,a,s), w=cross(a,b,s);
            if (u>=0 && v>=0 && w>=0)
                z[y*width+x]=(u*a[2]+v*b[2]+w*c[2])/area;
        }
    }
    return 0;
}

// Probe a small number of paired XY coordinates in each Trenton block.
// Points already passed the four-corner mask. Do not extrapolate holes.
extern "C" int probe(const Point *p, const Face *faces, int nf,
                     const Point *queries, int nq, double *z) {
    for (int i=0; i<nq; ++i) {
        const auto &s=queries[i];
        bool hit=false;
        for (int k=0; k<nf; ++k) {
            const auto [a,b,c]=faces[k];
            const auto &x=p[a], &y=p[b], &w=p[c];
            double u=cross(y,w,s);
            if (u < 0) continue;
            double v=cross(w,x,s);
            if (v < 0) continue;
            double t=cross(x,y,s);
            if (t < 0) continue;
            z[i]=(u*x[2]+v*y[2]+t*w[2])/(u+v+t);
            hit=true;
            break;
        }
        if (!hit) return i+1;
    }
    return 0;
}
