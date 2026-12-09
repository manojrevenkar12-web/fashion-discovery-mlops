package serve

import (
	"context"
	"errors"
	"math"
	"sort"
)

// NumFeatures is the length of the feature vector: affinity, popularity, trend, newness, price fit, return risk.
const NumFeatures = 6

// Request asks for one slate.
type Request struct {
	User         []float32 `json:"user"`               // customer embedding from the feature store; empty if unknown
	Anchor       int64     `json:"anchor"`             // product page the carousel sits on, -1 if none
	Size         int       `json:"size"`               // customer's size
	Category     int       `json:"category"`           // search query category, -1 for a carousel
	TypicalPrice float64   `json:"typical_price"`      // customer's typical spend per item
	Now          float64   `json:"now"`                // day, fractional
	Fallback     []int64   `json:"fallback,omitempty"` // precomputed carousel to serve if the model path fails
}

// Response is the slate and how it was produced.
type Response struct {
	Items  []int64   `json:"items"`
	Scores []float64 `json:"scores,omitempty"`
	Path   string    `json:"path"` // model | fallback_precomputed | fallback_popular
	Model  string    `json:"model"`
	Reason string    `json:"reason,omitempty"`
}

var errUnknownUser = errors.New("no customer embedding")

type cand struct {
	i   int
	aff float64
	s   float64
}

// Recommend serves one request. It never fails: when the model path is late or impossible it falls back.
func (c *Catalogue) Recommend(ctx context.Context, r Request) Response {
	res, err := c.modelPath(ctx, r)
	if err == nil {
		return res
	}
	return c.fallback(r, err.Error())
}

func (c *Catalogue) slots(r Request) int {
	if r.Category >= 0 {
		return c.snap.SlotsSearch
	}
	return c.snap.SlotsCarousel
}

func (c *Catalogue) modelPath(ctx context.Context, r Request) (Response, error) {
	if len(r.User) != c.dim {
		return Response{}, errUnknownUser
	}
	c.mu.RLock()
	defer c.mu.RUnlock()
	u := make([]float64, c.dim)
	for d, v := range r.User {
		u[d] = float64(v)
	}
	ai, hasAnchor := c.pos[r.Anchor]
	if r.Anchor >= 0 && hasAnchor {
		aw := c.snap.AnchorWeight
		for d := range u {
			u[d] = (1-aw)*u[d] + aw*c.emb[ai*c.dim+d]
		}
		u = normalise(u)
	}
	n := len(c.snap.Items)
	cs := make([]cand, 0, 1024)
	for i := 0; i < n; i++ {
		if i&4095 == 0 && ctx.Err() != nil {
			return Response{}, ctx.Err()
		}
		it := &c.snap.Items[i]
		if r.Category >= 0 && it.Category != r.Category {
			continue
		}
		if hasAnchor && i == ai && r.Anchor >= 0 {
			continue
		}
		if r.Size < 0 || r.Size >= len(c.stock[i]) || c.stock[i][r.Size] <= 0 {
			continue
		}
		var a float64
		row := c.emb[i*c.dim : (i+1)*c.dim]
		for d, x := range row {
			a += u[d] * x
		}
		cs = append(cs, cand{i: i, aff: a})
	}
	R := c.snap.Retrieval
	if len(cs) > R {
		sort.Slice(cs, func(x, y int) bool { return cs[x].aff > cs[y].aff || (cs[x].aff == cs[y].aff && cs[x].i < cs[y].i) })
		cs = cs[:R]
	}
	m := c.snap.Model
	scale := 1.0
	if m.ServingBug == "price_in_pence" {
		scale = 100
	}
	for k := range cs {
		f := c.features(cs[k].i, cs[k].aff, r, scale)
		var s float64
		for j := 0; j < NumFeatures; j++ {
			s += (f[j] - c.snap.Mean[j]) / c.snap.Std[j] * m.Weights[j]
		}
		cs[k].s = s
	}
	sort.SliceStable(cs, func(x, y int) bool { return cs[x].s > cs[y].s || (cs[x].s == cs[y].s && cs[x].i < cs[y].i) })
	k := c.slots(r)
	if len(cs) < k {
		k = len(cs)
	}
	out := Response{Items: make([]int64, k), Scores: make([]float64, k), Path: "model", Model: m.Name}
	for j := 0; j < k; j++ {
		out.Items[j] = c.snap.Items[cs[j].i].ID
		out.Scores[j] = cs[j].s
	}
	return out, nil
}

// features mirrors fdm.platform.ranking.raw_features for one item.
func (c *Catalogue) features(i int, aff float64, r Request, priceScale float64) [NumFeatures]float64 {
	it := &c.snap.Items[i]
	var f [NumFeatures]float64
	f[0] = aff
	f[1] = math.Log1p(it.Orders7d)
	f[2] = math.Log((it.Clicks2d/2 + 1) / (it.Clicks7d/7 + 1))
	if r.Now-it.Arrive < 7 {
		f[3] = 1
	}
	f[4] = -math.Abs(math.Log(it.Price*priceScale) - math.Log(r.TypicalPrice))
	f[5] = it.RetRate + 0.2*(1-aff)
	return f
}

// fallback serves the precomputed carousel if the request carries one, else the best sellers in stock in the size.
func (c *Catalogue) fallback(r Request, reason string) Response {
	k := c.slots(r)
	if len(r.Fallback) > 0 && r.Category < 0 {
		n := k
		if len(r.Fallback) < n {
			n = len(r.Fallback)
		}
		return Response{Items: append([]int64(nil), r.Fallback[:n]...), Path: "fallback_precomputed", Reason: reason}
	}
	c.mu.RLock()
	defer c.mu.RUnlock()
	cs := make([]cand, 0, 256)
	for i := range c.snap.Items {
		it := &c.snap.Items[i]
		if r.Category >= 0 && it.Category != r.Category {
			continue
		}
		if r.Size >= 0 && r.Size < len(c.stock[i]) && c.stock[i][r.Size] <= 0 {
			continue
		}
		cs = append(cs, cand{i: i, s: it.Orders7d})
	}
	sort.SliceStable(cs, func(x, y int) bool { return cs[x].s > cs[y].s })
	if len(cs) > k {
		cs = cs[:k]
	}
	out := Response{Path: "fallback_popular", Reason: reason}
	for _, x := range cs {
		out.Items = append(out.Items, c.snap.Items[x.i].ID)
	}
	return out
}
