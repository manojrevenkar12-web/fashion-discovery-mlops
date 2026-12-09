package serve

import (
	"context"
	"encoding/json"
	"fmt"
	"net/http"
	"sort"
	"sync"
	"sync/atomic"
	"time"
)

// Server exposes the catalogue over HTTP with a per-request deadline and Prometheus metrics.
type Server struct {
	Cat      *Catalogue
	Deadline time.Duration

	requests, fallbacks, stockEvents atomic.Int64
	lastStockLagMs                   atomic.Int64
	mu                               sync.Mutex
	latMs                            []float64
}

// Buckets of the latency histogram, in milliseconds.
var Buckets = []float64{2, 5, 10, 20, 40, 80, 120, 250}

// Handler wires the routes.
func (s *Server) Handler() http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("POST /v1/recommend", s.recommend)
	mux.HandleFunc("PUT /v1/stock", s.stock)
	mux.HandleFunc("PUT /v1/items", s.upsert)
	mux.HandleFunc("GET /healthz", func(w http.ResponseWriter, _ *http.Request) {
		writeJSON(w, http.StatusOK, map[string]any{"ok": true, "items": s.Cat.Len(), "model": s.Cat.snap.Model.Name})
	})
	mux.HandleFunc("GET /metrics", s.metrics)
	return mux
}

func (s *Server) recommend(w http.ResponseWriter, r *http.Request) {
	t0 := time.Now()
	var req Request
	if err := json.NewDecoder(http.MaxBytesReader(w, r.Body, 1<<16)).Decode(&req); err != nil {
		writeJSON(w, http.StatusBadRequest, map[string]string{"error": "invalid request body"})
		return
	}
	ctx, cancel := context.WithTimeout(r.Context(), s.Deadline)
	defer cancel()
	res := s.Cat.Recommend(ctx, req)
	s.requests.Add(1)
	if res.Path != "model" {
		s.fallbacks.Add(1)
	}
	s.observe(float64(time.Since(t0).Microseconds()) / 1000)
	writeJSON(w, http.StatusOK, res)
}

type stockEvent struct {
	Item    int64   `json:"item"`
	Size    int     `json:"size"`
	Units   int32   `json:"units"`
	EventTs float64 `json:"event_ts"` // unix seconds when the stock changed, for freshness
}

func (s *Server) stock(w http.ResponseWriter, r *http.Request) {
	var ev []stockEvent
	if err := json.NewDecoder(http.MaxBytesReader(w, r.Body, 1<<22)).Decode(&ev); err != nil {
		writeJSON(w, http.StatusBadRequest, map[string]string{"error": "invalid stock events"})
		return
	}
	for _, e := range ev {
		if err := s.Cat.ApplyStock(e.Item, e.Size, e.Units); err != nil {
			writeJSON(w, http.StatusUnprocessableEntity, map[string]string{"error": err.Error()})
			return
		}
		if e.EventTs > 0 {
			s.lastStockLagMs.Store(time.Since(time.Unix(0, int64(e.EventTs*1e9))).Milliseconds())
		}
		s.stockEvents.Add(1)
	}
	writeJSON(w, http.StatusOK, map[string]int{"applied": len(ev)})
}

func (s *Server) upsert(w http.ResponseWriter, r *http.Request) {
	var it Item
	if err := json.NewDecoder(http.MaxBytesReader(w, r.Body, 1<<16)).Decode(&it); err != nil || len(it.Emb) != s.Cat.dim {
		writeJSON(w, http.StatusBadRequest, map[string]string{"error": "invalid item"})
		return
	}
	s.Cat.Upsert(it)
	writeJSON(w, http.StatusOK, map[string]int64{"upserted": it.ID})
}

func (s *Server) observe(ms float64) {
	s.mu.Lock()
	s.latMs = append(s.latMs, ms)
	if len(s.latMs) > 50000 {
		s.latMs = s.latMs[25000:]
	}
	s.mu.Unlock()
}

func (s *Server) metrics(w http.ResponseWriter, _ *http.Request) {
	s.mu.Lock()
	lat := append([]float64(nil), s.latMs...)
	s.mu.Unlock()
	sort.Float64s(lat)
	w.Header().Set("Content-Type", "text/plain; version=0.0.4")
	fmt.Fprintf(w, "# TYPE discovery_requests_total counter\ndiscovery_requests_total %d\n", s.requests.Load())
	fmt.Fprintf(w, "# TYPE discovery_fallbacks_total counter\ndiscovery_fallbacks_total %d\n", s.fallbacks.Load())
	fmt.Fprintf(w, "# TYPE discovery_stock_events_total counter\ndiscovery_stock_events_total %d\n", s.stockEvents.Load())
	fmt.Fprintf(w, "# TYPE discovery_stock_lag_seconds gauge\ndiscovery_stock_lag_seconds %.3f\n", float64(s.lastStockLagMs.Load())/1000)
	fmt.Fprintf(w, "# TYPE discovery_request_duration_ms histogram\n")
	for _, b := range Buckets {
		fmt.Fprintf(w, "discovery_request_duration_ms_bucket{le=\"%g\"} %d\n", b, sort.SearchFloat64s(lat, b+1e-9))
	}
	fmt.Fprintf(w, "discovery_request_duration_ms_bucket{le=\"+Inf\"} %d\ndiscovery_request_duration_ms_count %d\n", len(lat), len(lat))
}

func writeJSON(w http.ResponseWriter, code int, v any) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(code)
	_ = json.NewEncoder(w).Encode(v)
}
