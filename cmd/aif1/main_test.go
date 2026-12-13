package main

import (
	"math"
	"testing"
)

func TestGrid(t *testing.T) {
	original := obj{"rear_wing": obj{"angle": 24.0}}
	rows, err := expand(candidate{original, 0}, nil, flags{"rear_wing.angle=18,24,24.0", "reserve=0,800"})
	if err != nil || len(rows) != 4 {
		t.Fatal(err, rows)
	}
	rows[0].Design["rear_wing"].(obj)["angle"] = 0.0
	if original["rear_wing"].(obj)["angle"] != 24.0 || rows[2].Design["rear_wing"].(obj)["angle"] != 24.0 {
		t.Fatal("mutation leaked")
	}
}

func TestErrors(t *testing.T) {
	for _, args := range [][]string{{"build", "--dry-run"}, {"search", "--rank", "race", "--grid", "reserve=0,800"}, {"tune", "--grid", "a=1"}, {"edit", "--reserve", "4"}} {
		if _, err := run(args); err == nil {
			t.Fatal(args)
		}
	}
	for _, key := range []string{"a=1", "rear_wing.angle=nan", "reserve=900"} {
		if _, err := expand(candidate{obj{"rear_wing": obj{}}, 0}, nil, flags{key}); err == nil {
			t.Fatal(key)
		}
	}
}

func TestRanking(t *testing.T) {
	lap := obj{"finish": 104.0, "race": obj{"finish": 108.0}}
	if score(lap, "total") != 212 || score(lap, "race") != 108 || score(lap, "qualifying") != 104 {
		t.Fatal(lap)
	}
	if !math.IsInf(score(obj{"finish": nil}, "qualifying"), 1) {
		t.Fatal("DNF ranked")
	}
}
