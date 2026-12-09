// Package serve is the recommendation and search serving path: retrieval over item embeddings with a size-aware
// stock filter, ranking with a linear model on standardised features, and a fallback that never returns an error
// to the shop when the model path is late or a customer is unknown. It mirrors src/fdm/platform/serve_ref.py; the
// parity test checks they agree on exported requests.
package serve

import (
	"encoding/json"
	"fmt"
	"math"
	"os"
	"sync"
)

// Item is one product as the platform knows it.
type Item struct {
	ID       int64     `json:"id"`
	Emb      []float32 `json:"emb"`
	Category int       `json:"category"`
	Price    float64   `json:"price"`
	Arrive   float64   `json:"arrive"`
	Orders7d float64   `json:"orders_7d"`
	Clicks2d float64   `json:"clicks_2d"`
	Clicks7d float64   `json:"clicks_7d"`
	RetRate  float64   `json:"ret_rate"`
	Stock    []int32   `json:"stock"` // units by size, as applied from the stock stream
}

// Model is one ranking model version.
type Model struct {
	Name       string    `json:"name"`
	Weights    []float64 `json:"weights"`
	ServingBug string    `json:"serving_bug,omitempty"`
}

// Snapshot is what the nightly build publishes: items, feature statistics, models, settings.
type Snapshot struct {
	Day           int       `json:"day"`
	Items         []Item    `json:"items"`
	Mean          []float64 `json:"mean"`
	Std           []float64 `json:"std"`
	Model         Model     `json:"model"`
	Retrieval     int       `json:"retrieval_candidates"`
	AnchorWeight  float64   `json:"anchor_weight"`
	SlotsCarousel int       `json:"slots_carousel"`
	SlotsSearch   int       `json:"slots_search"`
}

// Catalogue is the live, mutable serving state built from a snapshot.
type Catalogue struct {
	mu    sync.RWMutex
	snap  *Snapshot
	pos   map[int64]int
	dim   int
	emb   []float64 // flattened, n x dim
	stock [][]int32
}

// Load reads a snapshot file.
func Load(path string) (*Snapshot, error) {
	b, err := os.ReadFile(path)
	if err != nil {
		return nil, err
	}
	var s Snapshot
	if err := json.Unmarshal(b, &s); err != nil {
		return nil, fmt.Errorf("snapshot %s: %w", path, err)
	}
	if len(s.Items) == 0 || len(s.Mean) != NumFeatures || len(s.Std) != NumFeatures || len(s.Model.Weights) != NumFeatures {
		return nil, fmt.Errorf("snapshot %s: incomplete", path)
	}
	return &s, nil
}

// NewCatalogue indexes a snapshot for serving.
func NewCatalogue(s *Snapshot) *Catalogue {
	c := &Catalogue{snap: s, pos: make(map[int64]int, len(s.Items)), dim: len(s.Items[0].Emb)}
	c.emb = make([]float64, len(s.Items)*c.dim)
	c.stock = make([][]int32, len(s.Items))
	for i, it := range s.Items {
		c.pos[it.ID] = i
		for d, v := range it.Emb {
			c.emb[i*c.dim+d] = float64(v)
		}
		c.stock[i] = append([]int32(nil), it.Stock...)
	}
	return c
}

// ApplyStock sets the units of one size of one item, as the stock stream reports it.
func (c *Catalogue) ApplyStock(id int64, size int, units int32) error {
	c.mu.Lock()
	defer c.mu.Unlock()
	i, ok := c.pos[id]
	if !ok {
		return fmt.Errorf("unknown item %d", id)
	}
	if size < 0 || size >= len(c.stock[i]) {
		return fmt.Errorf("bad size %d", size)
	}
	c.stock[i][size] = units
	return nil
}

// Upsert adds a new arrival (embedded from attributes) or replaces an item, so it is servable within minutes.
func (c *Catalogue) Upsert(it Item) {
	c.mu.Lock()
	defer c.mu.Unlock()
	if i, ok := c.pos[it.ID]; ok {
		c.snap.Items[i] = it
		for d, v := range it.Emb {
			c.emb[i*c.dim+d] = float64(v)
		}
		c.stock[i] = append([]int32(nil), it.Stock...)
		return
	}
	c.pos[it.ID] = len(c.snap.Items)
	c.snap.Items = append(c.snap.Items, it)
	for _, v := range it.Emb {
		c.emb = append(c.emb, float64(v))
	}
	c.stock = append(c.stock, append([]int32(nil), it.Stock...))
}

// Len is the number of servable items.
func (c *Catalogue) Len() int {
	c.mu.RLock()
	defer c.mu.RUnlock()
	return len(c.snap.Items)
}

func normalise(v []float64) []float64 {
	var s float64
	for _, x := range v {
		s += x * x
	}
	s = math.Sqrt(s)
	out := make([]float64, len(v))
	for i, x := range v {
		out[i] = x / s
	}
	return out
}
