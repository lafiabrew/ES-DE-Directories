package main

import (
	"bytes"
	"encoding/binary"
	"fmt"
	"image"
	"image/png"
	"os"
	"os/exec"
	"os/signal"
	"strconv"
	"strings"
	"sync"
	"sync/atomic"
	"syscall"
	"time"
)

// budokai.py looks these up, because they differ between handhelds
var display, pad = os.Getenv("SCREEN"), os.Getenv("PAD")

type frame struct{ p []byte }

func (f frame) at(x, y int) (int, int, int) {
	i := (y*1920 + x) * 4
	return int(f.p[i]), int(f.p[i+1]), int(f.p[i+2])
}
func grab() (frame, error) {
	b, err := exec.Command("screencap", "-d", display).Output()
	if err != nil || len(b) < 1920*1080*4+16 {
		return frame{}, fmt.Errorf("screencap: %v, %d bytes", err, len(b))
	}
	return frame{b[16:]}, nil
}

type look struct {
	f   frame
	err error
}

// one capture takes about 0.15 s, so several overlap and arrive in order
func watch() func() (frame, error) {
	feed := make(chan chan look, 3)
	go func() {
		for {
			c := make(chan look, 1)
			feed <- c
			go func() {
				f, err := grab()
				c <- look{f, err}
			}()
			time.Sleep(33 * time.Millisecond)
		}
	}()
	return func() (frame, error) {
		l := <-<-feed
		return l.f, l.err
	}
}

// hud: the green infinity sign between the bars
func (f frame) hud() bool {
	n := 0
	for x := 900; x < 1020; x += 4 {
		for y := 85; y < 150; y += 4 {
			r, g, b := f.at(x, y)
			if g > 170 && g > r+60 && g > b+40 {
				n++
			}
		}
	}
	return n > 8
}

// health: green layer 200-300, yellow 100-200, orange 0-100
func (f frame) health(x0, x1 int) int {
	var c [3]int
	n := 0
	for x := x0; x < x1; x += 4 {
		r, g, b := f.at(x, 118)
		n++
		switch {
		case g > 150 && g > r+50 && g > b+50:
			c[2]++
		case r > 190 && g > 155 && b < 130:
			c[1]++
		case r > 180 && g > 80 && g < 150 && b < 80:
			c[0]++
		}
	}
	for l := 2; l >= 0; l-- {
		if c[l]*100/n >= 2 {
			return l*100 + c[l]*100/n
		}
	}
	return 0
}

// ki: the number beside a health bar, -1 when unreadable
func (f frame) ki(bar int) int {
	x0 := 270
	if bar > 0 {
		x0 = 1569
	}
	best, n := 90, -1
	var m [23 * 27]byte
	lit := 0
	for j := 0; j < 23; j++ {
		for i := 0; i < 27; i++ {
			r, g, b := f.at(x0+3*i, 135+3*j)
			m[j*27+i] = '0'
			if r > 190 && g > 130 && b < 150 {
				m[j*27+i] = '1'
				lit++
			}
		}
	}
	if lit < 30 {
		return -1
	}
	for _, d := range digits {
		k := 0
		for i := range m {
			if m[i] != d.m[i] {
				k++
			}
		}
		if k < best {
			best, n = k, d.n
		}
	}
	return n
}

// mine: which bar is Goku's, from the yellow player name. -1 left, +1 right, 0 unclear
func (f frame) mine() int {
	count := func(x0, x1 int) int {
		n := 0
		for y := 214; y < 248; y += 3 {
			for x := x0; x < x1; x += 3 {
				r, g, b := f.at(x, y)
				if r > 190 && g > 190 && b < 150 {
					n++
				}
			}
		}
		return n
	}
	l, r := count(84, 285), count(1605, 1845)
	if l > 60 && l > 3*r {
		return -1
	}
	if r > 60 && r > 3*l {
		return 1
	}
	return 0
}

// side: +1 when Goku's orange gi is on the right, -1 on the left, 0 unclear
func (f frame) side() int {
	l, r := 0, 0
	for y := 360; y < 940; y += 12 {
		for x := 60; x < 1860; x += 12 {
			a, g, b := f.at(x, y)
			if a > 190 && g > 80 && g < 150 && b < 70 {
				if x < 960 {
					l++
				} else {
					r++
				}
			}
		}
	}
	if r > 2*l+15 {
		return 1
	}
	if l > 2*r+15 {
		return -1
	}
	return 0
}

// grass: percent of grass behind Goku at floor height
func (f frame) grass(side int) int {
	x0 := 1450
	if side < 0 {
		x0 = 70
	}
	n, t := 0, 0
	for y := 640; y < 840; y += 10 {
		for x := x0; x < x0+400; x += 10 {
			r, g, b := f.at(x, y)
			t++
			if g > r+6 && g > b+35 && g < 190 {
				n++
			}
		}
	}
	return n * 100 / t
}

var dev *os.File
var mu sync.Mutex
var held = map[string]bool{}
var keys = map[string]uint16{"A": 304, "B": 305, "X": 307, "Y": 308, "S": 315}
var hats = map[string][2]int{"L": {16, -1}, "R": {16, 1}, "U": {17, -1}, "D": {17, 1}}

func emit(t, c uint16, v int32) {
	var b bytes.Buffer
	binary.Write(&b, binary.LittleEndian, [2]int64{})
	binary.Write(&b, binary.LittleEndian, t)
	binary.Write(&b, binary.LittleEndian, c)
	binary.Write(&b, binary.LittleEndian, v)
	dev.Write(b.Bytes())
}
func set(k string, on bool) {
	mu.Lock()
	defer mu.Unlock()
	if held[k] == on {
		return
	}
	held[k] = on
	v := int32(0)
	if h, ok := hats[k]; ok {
		if on {
			v = int32(h[1])
		}
		emit(3, uint16(h[0]), v)
	} else {
		if on {
			v = 1
		}
		emit(1, keys[k], v)
	}
	emit(0, 0, 0)
}
func release() {
	for k := range keys {
		set(k, false)
	}
	for k := range hats {
		set(k, false)
	}
}

type step struct {
	k       string
	on, off int
}

// confirmed: the combo being played has done damage
var confirmed atomic.Bool

// face: average colour of Goku's portrait, which changes with his form
func (f frame) face(bar int) [3]int {
	x0 := 30
	if bar > 0 {
		x0 = 1710
	}
	var c [3]int
	n := 0
	for y := 80; y < 200; y += 4 {
		for x := x0; x < x0+180; x += 4 {
			r, g, b := f.at(x, y)
			c[0] += r
			c[1] += g
			c[2] += b
			n++
		}
	}
	return [3]int{c[0] / n, c[1] / n, c[2] / n}
}

var cancel chan struct{}
var done chan struct{}

func wait(ms int, c chan struct{}) bool {
	select {
	case <-c:
		return false
	case <-time.After(time.Duration(ms) * time.Millisecond):
		return true
	}
}
func play(s []step) {
	halt()
	c, d := make(chan struct{}), make(chan struct{})
	cancel, done = c, d
	go func() {
		defer close(d)
		for _, x := range s {
			// "?" means only carry on if the combo is landing
			if strings.HasPrefix(x.k, "?") {
				x.k = x.k[1:]
				for i := 0; i < 12 && !confirmed.Load(); i++ {
					if !wait(20, c) {
						return
					}
				}
				if !confirmed.Load() {
					return
				}
				fmt.Println("finisher", x.k)
			} else if strings.HasPrefix(x.k, "!") {
				x.k = x.k[1:]
				fmt.Println("open finisher", x.k)
			}
			for _, k := range x.k {
				set(string(k), true)
			}
			ok := wait(x.on, c)
			for _, k := range x.k {
				set(string(k), false)
			}
			if !ok || !wait(x.off, c) {
				return
			}
		}
	}()
}
func halt() {
	if cancel != nil {
		close(cancel)
		<-done
		cancel = nil
	}
}
func busy() bool {
	if cancel == nil {
		return false
	}
	select {
	case <-done:
		return false
	default:
		return true
	}
}
func save(f frame, name string) {
	m := image.NewRGBA(image.Rect(0, 0, 640, 360))
	for y := 0; y < 360; y++ {
		for x := 0; x < 640; x++ {
			i, o := (y*3*1920+x*3)*4, m.PixOffset(x, y)
			copy(m.Pix[o:o+4], f.p[i:i+4])
		}
	}
	go func() {
		w, err := os.Create(name)
		if err != nil {
			return
		}
		png.Encode(w, m)
		w.Close()
	}()
}

// lab: play exact inputs and report the damage. "+B" holds, "-B" lets go, "RY:60" presses, ".:100" waits
func lab(dir string, seqs []string) {
	for i, q := range seqs {
		f, err := grab()
		if err != nil {
			fmt.Println(err)
			return
		}
		x0, x1 := 1110, 1700
		if f.mine() > 0 {
			x0, x1 = 216, 804
		}
		before, low := f.health(x0, x1), 999
		fin := make(chan struct{})
		go func() {
			defer close(fin)
			for _, t := range strings.Fields(q) {
				if t[0] == '+' || t[0] == '-' {
					set(t[1:], t[0] == '+')
					continue
				}
				k, d, _ := strings.Cut(t, ":")
				ms, _ := strconv.Atoi(d)
				if ms == 0 {
					ms = 50
				}
				if k != "." {
					for _, c := range k {
						set(string(c), true)
					}
				}
				time.Sleep(time.Duration(ms) * time.Millisecond)
				if k != "." {
					for _, c := range k {
						set(string(c), false)
					}
					time.Sleep(60 * time.Millisecond)
				}
			}
		}()
		var end time.Time
		shots, lastKi, kis := 0, -1, ""
		for end.IsZero() || time.Since(end) < 2200*time.Millisecond {
			if end.IsZero() {
				select {
				case <-fin:
					end = time.Now()
				default:
				}
			}
			f, err := grab()
			if err != nil {
				break
			}
			if k := f.ki(-1); k >= 0 && k != lastKi {
				kis += fmt.Sprint(k, " ")
				lastKi = k
			}
			if h := f.health(x0, x1); f.mine() != 0 && h > 0 && h < low {
				low = h
			}
			if !end.IsZero() && shots < 3 && time.Since(end) > time.Duration(shots*700)*time.Millisecond {
				save(f, fmt.Sprintf("%s/lab%02d_%d.png", dir, i, shots))
				shots++
			}
		}
		release()
		fmt.Printf("%2d goku %d foe %d -> %d  ki %s %s\n", i, f.mine(), before, low, kis, q)
		time.Sleep(1200 * time.Millisecond)
	}
}

// bars: Goku's health, then the opponent's
func bars(f frame, bar int) (int, int) {
	l, r := f.health(216, 804), f.health(1110, 1700)
	if bar < 0 {
		return l, r
	}
	return r, l
}

func main() {
	if len(os.Args) < 2 {
		fmt.Println("Run it through the Makefile: make budokai")
		os.Exit(2)
	}
	if os.Args[1] == "screen" {
		if err := showScreen(); err != nil {
			fmt.Println(err)
			os.Exit(1)
		}
		return
	}
	if os.Args[1] == "test" {
		for _, n := range os.Args[2:] {
			r, _ := os.Open(n)
			m, _ := png.Decode(r)
			f := frame{make([]byte, 1920*1080*4)}
			for y := 0; y < 1080; y++ {
				for x := 0; x < 1920; x++ {
					a, g, b, _ := m.At(x, y).RGBA()
					i := (y*1920 + x) * 4
					f.p[i], f.p[i+1], f.p[i+2] = byte(a>>8), byte(g>>8), byte(b>>8)
				}
			}
			s := f.side()
			fmt.Println(n, "hud", f.hud(), "foe", f.health(216, 804), "right", f.health(1110, 1700), "mine", f.mine(), "ki", f.ki(-1), f.ki(1), "side", s, "grass", f.grass(s))
		}
		return
	}
	if os.Args[1] == "won" || os.Args[1] == "lost" {
		b := load()
		v := 40.0
		if os.Args[1] == "won" {
			b.Wins++
		} else {
			b.Losses++
			v = -40
		}
		if os.Args[1] == "won" && b.LastFoe > 15 {
			b.RingWins++
			v = 100
		}
		if b.LastArm != "" {
			b.add(b.LastWhere, b.LastArm, v)
			b.LastArm = ""
		}
		// losing with health left means a ring-out
		if os.Args[1] == "lost" && b.LastMe > 15 && b.LastRecover != "" {
			b.RingOuts++
			b.add("recover", b.LastRecover, -40)
		}
		b.LastRecover = ""
		b.save()
		b.show()
		return
	}
	if len(os.Args) < 3 {
		fmt.Println("Run it through the Makefile: make budokai")
		os.Exit(2)
	}
	dir := os.Args[2]
	var err error
	if dev, err = os.OpenFile(pad, os.O_WRONLY, 0); err != nil {
		fmt.Println(err)
		os.Exit(1)
	}
	sig := make(chan os.Signal, 1)
	signal.Notify(sig, syscall.SIGINT, syscall.SIGTERM, syscall.SIGHUP)
	go func() { <-sig; release(); os.Exit(1) }()
	defer release()
	if os.Args[1] == "press" {
		set(os.Args[2], true)
		time.Sleep(70 * time.Millisecond)
		return
	}
	if os.Args[1] == "lab" {
		lab(dir, os.Args[3:])
		return
	}
	secs, _ := strconv.Atoi(os.Args[1])
	t0 := time.Now()
	seen := false
	lastSkip := t0
	var lastHud, guardUntil, stepEnd time.Time
	side, me, foe, lastMe, lastFoe := 1, 0, 0, 0, 0
	mind := load()
	ki, form := -1, 0
	var powerAt, hurtAt, seenAt time.Time
	recover, recAt, recMe, recEdge := "", t0, 0, 0
	trying, tryWhere, tryWait, me0, foe0, extra := "", "", "", 0, 0, 0
	edge0, foeEdge0, out, escEdge, escMe, esc := 0, 0, 0, 0, 0, ""
	var landAt time.Time
	limit := 550 * time.Millisecond
	mode, start, hit := "guard", time.Now(), false
	n, saved, bar, flips := 0, 0, 1, 0
	next := watch()
	for time.Since(t0) < time.Duration(secs)*time.Second {
		f, err := next()
		if err != nil {
			fmt.Println(err)
			break
		}
		n++
		now := time.Now()
		if !seen && now.Sub(t0) > 45*time.Second {
			fmt.Println("no fight")
			break
		}
		on := f.hud()
		if on && !seen && (f.mine() == 0 || f.health(1110, 1700) == 0 || f.health(216, 804) == 0) {
			on = false
		}
		if !on {
			if seen && now.Sub(lastHud) > 5*time.Second {
				break
			}
			if seen {
				halt()
				set("B", false)
			}
			// Start skips the intro; if it pauses instead, the next one unpauses
			if !seen && now.Sub(lastSkip) > 2500*time.Millisecond {
				lastSkip = now
				play([]step{{"S", 70, 100}})
			}
			continue
		}
		if !seen {
			halt()
			seen = true
			bar = f.mine()
			seenAt = now
			side = bar
			lastMe, lastFoe = bars(f, bar)
			guardUntil = now.Add(500 * time.Millisecond)
			fmt.Printf("%.1f fight on, goku bar %d\n", now.Sub(t0).Seconds(), bar)
		}
		lastHud = now
		if s := f.side(); s != 0 && s != side {
			if flips++; flips >= 6 {
				side, flips = s, 0
			}
		} else {
			flips = 0
		}
		me, foe = bars(f, bar)
		// a flash can hide a bar for a frame
		if me == 0 {
			me = lastMe
		}
		if foe == 0 {
			foe = lastFoe
		}
		edge, foeEdge := f.grass(side), f.grass(-side)
		hurt, landed := lastMe-me >= 2, lastFoe-foe >= 2
		if hurt || landed || n%8 == 0 {
			fmt.Printf("%.1f %s foe %d me %d side %d edge %d foeEdge %d\n", now.Sub(t0).Seconds(), mode, foe, me, side, edge, foeEdge)
		}
		// after a knock, compare ways to recover by the damage and ground lost in the next 1.5 s
		scoreRecovery := func() {
			if recover != "" {
				lost := float64(recMe-me) + 0.5*float64(edge-recEdge)
				mind.add("recover", recover, -lost)
				mind.LastRecover = recover
				recover = ""
			}
		}
		if recover != "" && now.Sub(recAt) > 1500*time.Millisecond {
			scoreRecovery()
		}
		if hurt && recover == "" {
			recover = mind.pick("recover", []string{"hold", "mash", "mash forward"})
			recAt, recMe, recEdge = now, me, edge
		}
		mind.LastMe, mind.LastFoe = me, foe
		if landed {
			landAt = now
		}
		if hurt {
			hurtAt = now
		}
		if k := f.ki(bar); k >= 0 {
			if k != ki {
				fmt.Printf("%.1f ki %d form %d face %v\n", now.Sub(t0).Seconds(), k, form, f.face(bar))
			}
			ki = k
		}
		// forms seem to fade when ki runs out, so start again from the first
		if ki == 0 {
			form = 0
		}
		lastMe, lastFoe = me, foe
		if n%12 == 0 {
			save(f, fmt.Sprintf("%s/b%03d.png", dir, saved))
			saved++
		}
		fwd := "L"
		if side < 0 {
			fwd = "R"
		}
		settle := func() {
			if trying != "" {
				// ground counts as well as damage
				v := float64((foe0-foe)-(me0-me)) + 0.3*float64((foeEdge-foeEdge0)-(edge-edge0))
				mind.add(tryWhere, trying, v)
				mind.add("block", tryWait, v)
				mind.LastWhere, mind.LastArm = tryWhere, trying
				trying = ""
			}
		}
		guard := func(ms int) {
			ms += extra
			halt()
			set("B", true)
			mode = "guard"
			guardUntil = now.Add(time.Duration(ms) * time.Millisecond)
		}
		// grass on both sides for a while means someone is already out
		if edge > 80 && foeEdge > 80 {
			out++
		} else {
			out = 0
		}
		if out >= 8 {
			halt()
			release()
			mode = "guard"
			continue
		}
		switch mode {
		case "guard":
			recovering := recover != "" && recover != "hold" && now.Sub(recAt) < 900*time.Millisecond
			set("B", !recovering || now.Sub(recAt).Milliseconds()/80%2 == 0)
			set(fwd, recovering && recover == "mash forward")
			if hurt {
				guardUntil = now.Add(350 * time.Millisecond)
			}
			if now.After(guardUntil) {
				set("B", false)
				set("L", false)
				set("R", false)
				if form < 4 && ki >= form+2 && now.Sub(seenAt) > 3*time.Second && edge <= 12 && edge <= 2 && foe0-foe >= 18 && now.Sub(landAt) < 700*time.Millisecond && now.Sub(hurtAt) > 1200*time.Millisecond && now.Sub(powerAt) > 2500*time.Millisecond {
					settle()
					mode, powerAt = "power", now
					play([]step{{"", 0, 60}, {"YXB", 90, 1000}})
				} else if edge > 12 && now.Sub(stepEnd) > 1200*time.Millisecond {
					mode = "advance"
					stepEnd = now
					settle()
					esc, escEdge, escMe = mind.pick("slip", []string{"BD 70", "BU 70", "BD 350", "BU 350"}), edge, me
					dir, ms, _ := strings.Cut(esc, " ")
					hold, _ := strconv.Atoi(ms)
					play([]step{{dir, hold, 120}, {dir, hold, 200}})
				} else {
					mode, start, hit = "attack", now, false
					where := "middle"
					if foeEdge > 12 && foeEdge > edge {
						where = "foe edge"
					} else if edge > 12 {
						where = "own edge"
					}
					settle()
					arms := []string{"XXXX", "YYXX", "YYYXX", "YYYYY", "G"}
					if where == "foe edge" && (foe > 110 || ki < 1) {
						// only what launches, scored afresh for ring-outs
						where = "ring out"
						arms = []string{"XXXX", "YYXX", "YYYXX", "G"}
					} else if spare := ki - 1; form >= 4 || ki >= 4 || foe <= 110 {
						// a weak foe gets everything, whether or not the combo lands
						if foe <= 110 {
							if ki >= 2 {
								where, arms = "finish", []string{"YYYY!A", "YYXX!A"}
							} else if ki >= 1 {
								where, arms = "finish", []string{"YYYY!A"}
							}
						} else if spare >= 2 {
							where, arms = "super", []string{"YYXX?A", "YYYY?A"}
						} else if spare >= 1 {
							where, arms = "super", []string{"YYYY?A"}
						}
					}
					name := mind.pick(where, arms)
					wait := mind.pick("block", []string{"0", "250", "600"})
					extra, _ = strconv.Atoi(wait)
					trying, tryWhere, tryWait, me0, foe0 = name, where, wait, me, foe
					edge0, foeEdge0 = edge, foeEdge
					seq := []step{{fwd, 120, 0}}
					limit = 550 * time.Millisecond
					if now.Sub(landAt) < 900*time.Millisecond {
						// the foe was just knocked back, so dash after them
						seq = []step{{fwd, 50, 50}, {fwd, 350, 60}}
						limit = 1100 * time.Millisecond
					}
					confirmed.Store(false)
					open := strings.Contains(name, "!")
					combo, finish, special := strings.Cut(strings.Replace(name, "!", "?", 1), "?")
					for _, k := range combo {
						if k == 'G' {
							seq = append(seq, step{"YB", 90, 300})
							continue
						}
						seq = append(seq, step{string(k), 50, 60})
					}
					if special {
						lead := "?"
						if open {
							// don't cut it short for missing
							lead, limit = "!", 2500*time.Millisecond
						}
						seq = append(seq, step{lead + finish, 60, 900})
					}
					if !special {
						seq[len(seq)-1].off = 450
					}
					play(seq)
				}
			}
		case "power":
			if n%3 == 0 {
				save(f, fmt.Sprintf("%s/pw%05d.png", dir, now.Sub(t0).Milliseconds()/10))
			}
			if hurt {
				fmt.Printf("%.1f power-up interrupted\n", now.Sub(t0).Seconds())
				guard(200)
			} else if !busy() {
				form++
				fmt.Printf("%.1f power-up %d pressed, ki %d\n", now.Sub(t0).Seconds(), form, ki)
				save(f, fmt.Sprintf("%s/power%d_%03d.png", dir, form, saved))
				saved++
				guard(50)
			}
		case "advance":
			if hurt || !busy() {
				mind.add("slip", esc, float64(escEdge-edge)-float64(escMe-me))
				guard(40)
			}
		case "attack":
			hit = hit || landed
			if landed {
				confirmed.Store(true)
			}
			if hurt && !landed {
				guard(450)
			} else if !hit && now.Sub(start) > limit {
				guard(250)
			} else if !busy() {
				if now.Sub(landAt) < 800*time.Millisecond {
					extra = 0
				}
				guard(40)
			}
		}
	}
	halt()
	release()
	if trying != "" {
		v := float64((foe0 - foe) - (me0 - me))
		mind.add(tryWhere, trying, v)
		mind.add("block", tryWait, v)
		mind.LastWhere, mind.LastArm = tryWhere, trying
	}
	if seen {
		mind.save()
	}
	fmt.Printf("end %.1fs frames %d foe %d me %d seen %v\n", time.Since(t0).Seconds(), n, foe, me, seen)
}
