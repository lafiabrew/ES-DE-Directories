package main

import (
	"encoding/json"
	"fmt"
	"math"
	"os"
	"sort"
)

const memory = "/data/local/tmp/thorlearn.json"

type score struct {
	N   int
	Sum float64
}
type brain struct {
	RingWins, LastFoe  int
	Scores             map[string]map[string]*score
	LastWhere, LastArm string
	Wins, Losses       int
	RingOuts, LastMe   int
	LastRecover        string
}

func load() *brain {
	b := &brain{}
	if d, err := os.ReadFile(memory); err == nil {
		if err := json.Unmarshal(d, b); err != nil {
			fmt.Println("memory unreadable:", err)
			os.Exit(1)
		}
	}
	if b.Scores == nil {
		b.Scores = map[string]map[string]*score{}
	}
	return b
}
func (b *brain) save() {
	d, _ := json.MarshalIndent(b, "", " ")
	if os.WriteFile(memory+".new", d, 0644) == nil {
		os.Rename(memory+".new", memory)
	}
}
func (b *brain) add(where, arm string, v float64) {
	if b.Scores[where] == nil {
		b.Scores[where] = map[string]*score{}
	}
	s := b.Scores[where][arm]
	if s == nil {
		s = &score{}
		b.Scores[where][arm] = s
	}
	s.N++
	s.Sum += v
}

// pick tries everything twice, then favours the best average, with a bonus for what's rarely tried
func (b *brain) pick(where string, arms []string) string {
	total := 1
	for _, a := range arms {
		if s := b.Scores[where][a]; s != nil {
			total += s.N
		}
	}
	best, top := arms[0], math.Inf(-1)
	for _, a := range arms {
		s := b.Scores[where][a]
		v := 1000.0
		if s != nil && s.N >= 2 {
			v = s.Sum/float64(s.N) + 8*math.Sqrt(math.Log(float64(total))/float64(s.N))
		} else if s != nil {
			v = 999
		}
		if v > top {
			best, top = a, v
		}
	}
	return best
}
func (b *brain) show() {
	fmt.Printf("ring-out wins %d\n", b.RingWins)
	fmt.Printf("record %d won, %d lost, %d by ring-out\n", b.Wins, b.Losses, b.RingOuts)
	var ws []string
	for w := range b.Scores {
		ws = append(ws, w)
	}
	sort.Strings(ws)
	for _, w := range ws {
		fmt.Printf("  %-8s", w)
		for a, s := range b.Scores[w] {
			fmt.Printf(" %s:%+.1f(x%d)", a, s.Sum/float64(s.N), s.N)
		}
		fmt.Println()
	}
}
