#include <algorithm>
#include <cmath>
#include <cstdint>
// Invert the weighted empirical distribution of sorted block residuals without
// replicating every vertex at every visit. Use the same linear P95 as NumPy.
extern "C" double p95(int n, const double* z, const int64_t* ends, const int64_t* visits) {
    int64_t count=0;
    double hi=0;
    for(int i=0;i<n;++i) if(visits[i] && ends[i+1]>ends[i]){
        count+=visits[i]*(ends[i+1]-ends[i]);
        hi=std::max(hi,z[ends[i+1]-1]);
    }
    auto kth=[&](int64_t k){
        double lo=0,top=hi;
        for(int iter=0;iter<64 && top-lo>1e-12;++iter){
            double mid=(lo+top)*.5;
            int64_t cumulative=0;
            for(int i=0;i<n;++i) if(visits[i]){
                auto a=z+ends[i],b=z+ends[i+1];
                cumulative+=visits[i]*(std::upper_bound(a,b,mid)-a);
            }
            if(cumulative>k) top=mid; else lo=mid;
        }
        return top;
    };
    if(count==0) return NAN;
    auto rank=(count-1)*.95;
    double frac=rank-std::floor(rank);
    return kth(std::floor(rank))*(1-frac)+kth(std::ceil(rank))*frac;
}
