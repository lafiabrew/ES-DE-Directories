package main

import (
	"encoding/hex"
	"fmt"
	"strings"
)

// grid: the average colour of each of 16 by 9 blocks
func (f frame) grid() []int {
	var out []int
	for cy := 0; cy < 9; cy++ {
		for cx := 0; cx < 16; cx++ {
			var t [3]int
			for j := 0; j < 6; j++ {
				for i := 0; i < 6; i++ {
					r, g, b := f.at(cx*120+10+i*20, cy*120+10+j*20)
					t[0] += r
					t[1] += g
					t[2] += b
				}
			}
			out = append(out, t[0]/36, t[1]/36, t[2]/36)
		}
	}
	return out
}

// screen: which menu this is, or "unknown"
func (f frame) screen() (string, int) {
	grid := f.grid()
	name, best := "unknown", 14
	closest := 999
	for k, v := range screens {
		want, err := hex.DecodeString(v)
		if err != nil || len(want) != len(grid) {
			panic("screens.go: " + k)
		}
		d := 0
		for i, c := range grid {
			if x := c - int(want[i]); x < 0 {
				d -= x
			} else {
				d += x
			}
		}
		d /= len(grid)
		closest = min(closest, d)
		if d < best {
			// a menu with several looks has more words after its name
			name, _, _ = strings.Cut(k, " ")
			best = d
		}
	}
	return name, closest
}

func showScreen() error {
	f, err := grab()
	if err != nil {
		return err
	}
	name, distance := f.screen()
	fmt.Println(name, distance)
	return nil
}
