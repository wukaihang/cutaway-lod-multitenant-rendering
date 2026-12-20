// Scalar double precision CPU selector. No access to offline evaluation buffers.
#include <algorithm>
#include <array>
#include <cmath>
#include <queue>
#include <tuple>
#include <vector>
using Vec = std::array<double,3>;
struct Meta { Vec lo,hi; double start,end,first,last; };
struct Level {double start,count,ez,pair;};
using Row = std::array<Level,5>;
using Errors = std::array<double,5>;
enum Method { REF, UNIFORM, SSE, CAFE, UNWEIGHTED, HEIGHT, GREEDY };
static double dot(const double* v,const Vec& p) {
    return v[0]*p[0]+v[1]*p[1]+v[2]*p[2]+v[3];
}
static bool inside(const Vec& p,const double* m,const double* plane){
    double w=dot(m+12,p);
    return w>0 && dot(plane,p)>=0 && std::abs(dot(m,p))<=w &&
        std::abs(dot(m+4,p))<=w && std::abs(dot(m+8,p))<=w;
}
static bool active(const Meta &b,const double *m,const double* plane) {
    for(int k=0;k<7;++k){
        double v[4];
        for(int j=0;j<4;++j)
            v[j]= k==6?plane[j]:m[12+j]+(k<3?1.:-1.)*m[4*(k%3)+j];
        double d=v[3];
        for(int j=0;j<3;++j) d+=v[j]*(v[j]>=0?b.hi[j]:b.lo[j]);
        if(d<0) return false;
    }
    return true;
}
extern "C" int select_lod(int n,const Meta* meta,const Row* table,const Vec* samples,
    const Vec* pairs,const double* m,const double* plane,int mode,int div,
    signed char* levels,double* result) {
    std::vector<int> ids;
    std::vector<Errors> errors(n);
    std::vector<double> values,scale(n);
    int ref=0, total=0;
    for(int i=0;i<n;++i){
        const Meta& b=meta[i];
        levels[i]=-1;
        if(!active(b,m,plane)) continue;
        ids.push_back(i);
        ref+=int(table[i][0].count);
        double depth=m[15];
        for(int j=0;j<3;++j) depth+=m[12+j]*(m[12+j]>=0?b.lo[j]:b.hi[j]);
        scale[i]=12.*540.*std::sqrt(3.)/std::max(3000.,depth);
        double a=1,beta=1;
        if(mode==CAFE || mode==HEIGHT || mode==GREEDY){
            int retained=0,both=0;
            for(int j=int(b.start);j<int(b.end);++j) retained+=inside(samples[j],m,plane);
            for(int j=int(b.first);j<int(b.last);++j)
                both+=inside(pairs[2*j],m,plane)&&inside(pairs[2*j+1],m,plane);
            a=retained/std::max(1.,b.end-b.start);
            beta=mode==HEIGHT?0.:both/std::max(1.,b.last-b.first);
        }
        int last=0;
        for(int k=0;k<5 && table[i][k].count;++k){
            const auto& l=table[i][k];
            double q=mode==SSE?l.ez*scale[i]:std::max(a*l.ez,beta*l.pair);
            errors[i][k]=q;
            if(mode>=SSE && mode!=GREEDY) values.push_back(q);
            last=k;
        }
        levels[i]=last;
        total+=int(table[i][last].count);
    }
    int budget=ref/div;
    result[0]=budget; result[1]=0; result[2]=0; result[3]=0; result[4]=ref;
    if(total>budget) return 1;
    if(ids.empty()) return 0;
    if(mode==UNIFORM || mode==REF){
        for(int k=0;k<5;++k){
            total=0;
            for(int i:ids) total+=int(table[i][std::min<int>(k,levels[i])].count);
            if(total<=budget){
                for(int i:ids) levels[i]=std::min<int>(k,levels[i]);
                result[2]=k;
                break;
            }
        }
    }else if(mode==GREEDY){
        // Begin at each block's minimum cost. Rank all strictly improving upgrades.
        using Candidate=std::tuple<double,int,int,int>;
        std::priority_queue<Candidate> heap;
        auto push=[&](int i){
            int k=levels[i];
            for(int j=0;j<k;++j){
                int dc=int(table[i][j].count-table[i][k].count);
                double gain=errors[i][k]-errors[i][j];
                if(gain>0 && dc>0) heap.emplace(gain/dc,-i,-j,k);
            }
        };
        for(int i:ids) push(i);
        while(!heap.empty()){
            auto [ratio,ni,nj,from]=heap.top(); heap.pop();
            int i=-ni,k=-nj;
            if(levels[i]!=from) continue;
            int dc=int(table[i][k].count-table[i][from].count);
            if(total+dc>budget) continue;
            total+=dc; levels[i]=k; push(i);
        }
        for(int i:ids) result[2]=std::max(result[2],errors[i][levels[i]]);
    }else{
        std::sort(values.begin(),values.end());
        auto feasible=[&](double eps){
            total=0;
            for(int i:ids){
                int best=-1;
                for(int k=0;k<5 && table[i][k].count;++k){
                    if(errors[i][k]>eps) continue;
                    if(best<0 || std::tie(table[i][k].count,errors[i][k],k)<
                                 std::tie(table[i][best].count,errors[i][best],best)) best=k;
                }
                if(best<0) return false;
                levels[i]=best;
                total+=int(table[i][best].count);
                if(total>budget) return false;
            }
            return true;
        };
        size_t l=0,r=values.size()-1;
        while(l<r){
            size_t mid=(l+r)/2;
            if(feasible(values[mid])) r=mid; else l=mid+1;
        }
        if(!feasible(values[l])) return 2;
        result[2]=values[l];
    }
    result[1]=total;
    for(int i:ids) result[3]=std::max(result[3],scale[i]*table[i][levels[i]].ez);
    return 0;
}
