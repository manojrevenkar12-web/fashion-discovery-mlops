package serve

import (
	"bytes"
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"strings"
	"testing"
	"time"
)

type fixture struct {
	Request  Request `json:"request"`
	Expected []int64 `json:"expected"`
}

func load(t *testing.T, snap, reqs string) (*Catalogue, []fixture) {
	t.Helper()
	s, err := Load(snap)
	if err != nil {
		t.Fatal(err)
	}
	b, err := os.ReadFile(reqs)
	if err != nil {
		t.Fatal(err)
	}
	var fx []fixture
	if err := json.Unmarshal(b, &fx); err != nil {
		t.Fatal(err)
	}
	return NewCatalogue(s), fx
}

// The gateway must serve exactly what the Python reference serves on the same snapshot and requests.
func TestParityWithPythonReference(t *testing.T) {
	for _, m := range []string{"prod_v1", "cand_skew"} {
		snap := "../testdata/snapshot.json"
		if m != "prod_v1" {
			snap = "../testdata/snapshot_" + m + ".json"
		}
		c, fx := load(t, snap, "../testdata/requests_"+m+".json")
		if len(fx) < 50 {
			t.Fatalf("%s: only %d fixtures", m, len(fx))
		}
		for i, f := range fx {
			got := c.Recommend(context.Background(), f.Request)
			if got.Path != "model" {
				t.Fatalf("%s request %d fell back: %s", m, i, got.Reason)
			}
			if len(got.Items) != len(f.Expected) {
				t.Fatalf("%s request %d: %d items, want %d", m, i, len(got.Items), len(f.Expected))
			}
			for k := range got.Items {
				if got.Items[k] != f.Expected[k] {
					t.Fatalf("%s request %d slot %d: %d, want %d", m, i, k, got.Items[k], f.Expected[k])
				}
			}
		}
	}
}

func TestSizeAwareStockFilter(t *testing.T) {
	c, fx := load(t, "../testdata/snapshot.json", "../testdata/requests_prod_v1.json")
	r := fx[0].Request
	first := c.Recommend(context.Background(), r).Items[0]
	if err := c.ApplyStock(first, r.Size, 0); err != nil {
		t.Fatal(err)
	}
	for _, id := range c.Recommend(context.Background(), r).Items {
		if id == first {
			t.Fatalf("item %d sold out in size %d but still served", first, r.Size)
		}
	}
	if err := c.ApplyStock(-5, 0, 1); err == nil {
		t.Fatal("unknown item accepted")
	}
}

func TestFallbacksNeverError(t *testing.T) {
	c, fx := load(t, "../testdata/snapshot.json", "../testdata/requests_prod_v1.json")
	r := fx[0].Request
	r.Category = -1
	r.User = nil
	got := c.Recommend(context.Background(), r)
	if got.Path != "fallback_popular" || len(got.Items) != c.snap.SlotsCarousel {
		t.Fatalf("unknown customer: path %s, %d items", got.Path, len(got.Items))
	}
	r = fx[1].Request
	r.Category = -1
	r.Fallback = []int64{1, 2, 3}
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	got = c.Recommend(ctx, r)
	if got.Path != "fallback_precomputed" || len(got.Items) != 3 {
		t.Fatalf("late model path: %+v", got)
	}
}

func TestNewArrivalServableAfterUpsert(t *testing.T) {
	c, fx := load(t, "../testdata/snapshot.json", "../testdata/requests_prod_v1.json")
	r := fx[2].Request
	r.Category = -1
	r.Anchor = -1
	e := make([]float32, len(r.User))
	copy(e, r.User) // the perfect match for this customer
	c.Upsert(Item{ID: 999999, Emb: e, Category: 0, Price: r.TypicalPrice, Arrive: r.Now, Stock: []int32{5, 5, 5, 5, 5, 5}})
	got := c.Recommend(context.Background(), r)
	found := false
	for _, id := range got.Items {
		found = found || id == 999999
	}
	if !found {
		t.Fatal("new arrival not served after upsert")
	}
}

func TestHTTP(t *testing.T) {
	c, fx := load(t, "../testdata/snapshot.json", "../testdata/requests_prod_v1.json")
	srv := &Server{Cat: c, Deadline: 200 * time.Millisecond}
	h := srv.Handler()
	body, _ := json.Marshal(fx[3].Request)
	rec := httptest.NewRecorder()
	h.ServeHTTP(rec, httptest.NewRequest(http.MethodPost, "/v1/recommend", bytes.NewReader(body)))
	var res Response
	if rec.Code != 200 || json.Unmarshal(rec.Body.Bytes(), &res) != nil || res.Path != "model" || res.Items[0] != fx[3].Expected[0] {
		t.Fatalf("recommend: %d %s", rec.Code, rec.Body.String())
	}
	rec = httptest.NewRecorder()
	h.ServeHTTP(rec, httptest.NewRequest(http.MethodPost, "/v1/recommend", strings.NewReader("{")))
	if rec.Code != http.StatusBadRequest {
		t.Fatalf("bad body: %d", rec.Code)
	}
	ev, _ := json.Marshal([]stockEvent{{Item: res.Items[0], Size: fx[3].Request.Size, Units: 0, EventTs: float64(time.Now().Unix())}})
	rec = httptest.NewRecorder()
	h.ServeHTTP(rec, httptest.NewRequest(http.MethodPut, "/v1/stock", bytes.NewReader(ev)))
	if rec.Code != 200 {
		t.Fatalf("stock: %d %s", rec.Code, rec.Body.String())
	}
	rec = httptest.NewRecorder()
	h.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/metrics", nil))
	for _, want := range []string{"discovery_requests_total 1", "discovery_stock_events_total 1", "discovery_request_duration_ms_bucket"} {
		if !strings.Contains(rec.Body.String(), want) {
			t.Fatalf("metrics missing %q:\n%s", want, rec.Body.String())
		}
	}
}
