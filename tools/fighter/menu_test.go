package main

import (
	"encoding/hex"
	"strings"
	"testing"
)

func TestEachMenuIsRecognised(t *testing.T) {
	for k, v := range screens {
		colours, err := hex.DecodeString(v)
		if err != nil {
			t.Fatal(k, err)
		}
		f := frame{make([]byte, 1920*1080*4)}
		for y := 0; y < 1080; y++ {
			for x := 0; x < 1920; x++ {
				copy(f.p[(y*1920+x)*4:], colours[(y/120*16+x/120)*3:][:3])
			}
		}
		want, _, _ := strings.Cut(k, " ")
		if name, distance := f.screen(); name != want || distance != 0 {
			t.Errorf("%s was seen as %s, %d away", k, name, distance)
		}
	}
}
