// Command gateway serves recommendations and search ranking from a nightly snapshot, with stock events and new
// arrivals applied live.
package main

import (
	"flag"
	"log"
	"net/http"
	"os"
	"time"

	"github.com/manojrevenkar12-web/fashion-discovery-mlops/gateway/serve"
)

func main() {
	snap := flag.String("snapshot", envOr("SNAPSHOT", "testdata/snapshot.json"), "nightly snapshot")
	addr := flag.String("addr", envOr("ADDR", ":8080"), "listen address")
	deadline := flag.Duration("deadline", 80*time.Millisecond, "model path deadline before falling back")
	flag.Parse()
	s, err := serve.Load(*snap)
	if err != nil {
		log.Fatal(err)
	}
	srv := &serve.Server{Cat: serve.NewCatalogue(s), Deadline: *deadline}
	log.Printf("serving %d items, model %s, on %s", len(s.Items), s.Model.Name, *addr)
	h := &http.Server{Addr: *addr, Handler: srv.Handler(), ReadHeaderTimeout: 5 * time.Second}
	log.Fatal(h.ListenAndServe())
}

func envOr(k, d string) string {
	if v := os.Getenv(k); v != "" {
		return v
	}
	return d
}
