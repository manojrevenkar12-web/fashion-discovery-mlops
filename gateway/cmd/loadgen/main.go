// Command loadgen measures the serving path in-process: CPU time per request and latency under concurrency, for a
// synthetic catalogue at the study's size and at full scale. The capacity study reads its output.
package main

import (
	"context"
	"encoding/json"
	"flag"
	"fmt"
	"math"
	"math/rand"
	"os"
	"runtime"
	"sort"
	"sync"
	"syscall"
	"time"

	"github.com/manojrevenkar12-web/fashion-discovery-mlops/gateway/serve"
)

func synthetic(n, dim int, r *rand.Rand) *serve.Snapshot {
	s := &serve.Snapshot{Retrieval: 150, AnchorWeight: 0.35, SlotsCarousel: 16, SlotsSearch: 24,
		Mean: []float64{0.5, 1, 0, 0.1, -0.5, 0.4}, Std: []float64{0.2, 1, 0.5, 0.3, 0.5, 0.1},
		Model: serve.Model{Name: "prod_v1", Weights: []float64{2.2, 0.55, 0.45, 0.25, 0.35, 0}}}
	for i := 0; i < n; i++ {
		e := make([]float32, dim)
		var norm float64
		for d := range e {
			x := r.NormFloat64()
			e[d] = float32(x)
			norm += x * x
		}
		for d := range e {
			e[d] /= float32(math.Sqrt(norm))
		}
		st := make([]int32, 6)
		for k := range st {
			st[k] = int32(r.Intn(4))
		}
		s.Items = append(s.Items, serve.Item{ID: int64(i), Emb: e, Category: r.Intn(12), Price: 10 + r.Float64()*80,
			Arrive: -r.Float64() * 60, Orders7d: float64(r.Intn(20)), Clicks2d: float64(r.Intn(30)), Clicks7d: float64(r.Intn(90)),
			RetRate: 0.2 + 0.2*r.Float64(), Stock: st})
	}
	return s
}

type result struct {
	Items        int     `json:"items"`
	Requests     int     `json:"requests"`
	Concurrency  int     `json:"concurrency"`
	CPUmsPerReq  float64 `json:"cpu_ms_per_request"`
	P50ms        float64 `json:"p50_ms"`
	P99ms        float64 `json:"p99_ms"`
	ThroughputPS float64 `json:"throughput_per_second"`
	Cores        int     `json:"cores"`
}

func cpu() time.Duration {
	var ru syscall.Rusage
	_ = syscall.Getrusage(syscall.RUSAGE_SELF, &ru)
	return time.Duration(ru.Utime.Nano() + ru.Stime.Nano())
}

func measure(n, reqs, conc int) result {
	r := rand.New(rand.NewSource(7))
	cat := serve.NewCatalogue(synthetic(n, 16, r))
	type job struct{ q serve.Request }
	jobs := make([]serve.Request, reqs)
	for i := range jobs {
		u := make([]float32, 16)
		for d := range u {
			u[d] = float32(r.NormFloat64())
		}
		cat0 := -1
		if r.Float64() < 0.4 {
			cat0 = r.Intn(12)
		}
		jobs[i] = serve.Request{User: u, Anchor: int64(r.Intn(n)), Size: r.Intn(6), Category: cat0, TypicalPrice: 30, Now: 0}
	}
	lat := make([]float64, reqs)
	var wg sync.WaitGroup
	next := make(chan int, reqs)
	for i := range jobs {
		next <- i
	}
	close(next)
	c0, t0 := cpu(), time.Now()
	for w := 0; w < conc; w++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			for i := range next {
				s := time.Now()
				cat.Recommend(context.Background(), jobs[i])
				lat[i] = float64(time.Since(s).Microseconds()) / 1000
			}
		}()
	}
	wg.Wait()
	wall, used := time.Since(t0), cpu()-c0
	sort.Float64s(lat)
	return result{Items: n, Requests: reqs, Concurrency: conc, CPUmsPerReq: float64(used.Microseconds()) / 1000 / float64(reqs),
		P50ms: lat[reqs/2], P99ms: lat[reqs*99/100], ThroughputPS: float64(reqs) / wall.Seconds(), Cores: runtime.NumCPU()}
}

func main() {
	out := flag.String("out", "", "write JSON here")
	reqs := flag.Int("requests", 3000, "requests per size")
	flag.Parse()
	conc := runtime.NumCPU()
	res := []result{measure(10380, *reqs, conc), measure(85000, *reqs/3, conc)}
	b, _ := json.MarshalIndent(map[string]any{"runs": res, "note": "brute-force retrieval over all items; synthetic catalogue"}, "", " ")
	fmt.Println(string(b))
	if *out != "" {
		_ = os.WriteFile(*out, append(b, '\n'), 0o644)
	}
}
