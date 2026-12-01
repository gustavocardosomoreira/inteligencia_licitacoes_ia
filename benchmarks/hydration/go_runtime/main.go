package main

import (
	"encoding/json"
	"flag"
	"fmt"
	"os"
	"sort"
	"time"
)

type Resource struct {
	State     string
	Attempted bool
}

type Candidate struct {
	WorkspaceID string
	CandidateID int
	NCP         string
	Position    int
	Rich        bool
	Resources   map[string]Resource
}

type Failure struct {
	CandidateID int
	Resource    string
}

type Fixture struct {
	ActiveWorkspace       string
	FocusedCandidateID    *int
	WorkspaceRecencyOrder []string
	FailOnce              []Failure
	Candidates            []Candidate
}

type Decision struct {
	WorkspaceID string
	CandidateID int
	NCP         string
	Track       string
	Resources   []string
}

var trackResources = map[string][]string{
	"metadata":  {"metadata", "items", "contratacao_files"},
	"atas":      {"ata_entities"},
	"contratos": {"contrato_entities"},
}
var trackOrder = []string{"metadata", "atas", "contratos"}
var trackWeight = map[string]int{"metadata": 70, "atas": 15, "contratos": 15}

func stateKey(workspace string, candidateID int, resource string) string {
	return fmt.Sprintf("%s|%d|%s", workspace, candidateID, resource)
}

func satisfied(candidate Candidate, resource string, completed map[string]bool) bool {
	state := candidate.Resources[resource]
	if resource == "metadata" && candidate.Rich && state.State == "unattempted" {
		return true
	}
	return state.State == "fresh" || state.State == "empty" ||
		completed[stateKey(candidate.WorkspaceID, candidate.CandidateID, resource)]
}

func chooseTrack(coverage map[string]int, eligible map[string]bool) string {
	total := 0
	for _, track := range trackOrder {
		total += coverage[track]
	}
	best := ""
	bestNumerator := 0
	for index, track := range trackOrder {
		if !eligible[track] {
			continue
		}
		numerator := trackWeight[track]*(total+1) - 100*coverage[track]
		if best == "" || numerator > bestNumerator ||
			(numerator == bestNumerator && index < trackIndex(best)) {
			best = track
			bestNumerator = numerator
		}
	}
	return best
}

func trackIndex(track string) int {
	for index, item := range trackOrder {
		if item == track {
			return index
		}
	}
	return 999
}

func selectWorkspace(candidates []Candidate, deferred, completed map[string]bool) *Decision {
	type metadataChoice struct {
		attempted bool
		position  int
		id        int
		candidate Candidate
	}
	var metadata []metadataChoice
	for _, candidate := range candidates {
		resource := candidate.Resources["metadata"]
		key := stateKey(candidate.WorkspaceID, candidate.CandidateID, "metadata")
		if satisfied(candidate, "metadata", completed) || deferred[key] {
			continue
		}
		if resource.State == "unattempted" || resource.State == "stale" || resource.State == "failed" {
			metadata = append(metadata, metadataChoice{
				attempted: resource.Attempted,
				position:  candidate.Position,
				id:        candidate.CandidateID,
				candidate: candidate,
			})
		}
	}
	if len(metadata) > 0 {
		sort.SliceStable(metadata, func(i, j int) bool {
			if metadata[i].attempted != metadata[j].attempted {
				return !metadata[i].attempted
			}
			if metadata[i].position != metadata[j].position {
				return metadata[i].position < metadata[j].position
			}
			return metadata[i].id < metadata[j].id
		})
		candidate := metadata[0].candidate
		return &Decision{
			WorkspaceID: candidate.WorkspaceID,
			CandidateID: candidate.CandidateID,
			NCP:         candidate.NCP,
			Track:       "metadata",
			Resources:   []string{"metadata"},
		}
	}

	coverage := map[string]int{"metadata": 0, "atas": 0, "contratos": 0}
	type pendingChoice struct {
		track     string
		position  int
		id        int
		candidate Candidate
		resources []string
		attempted bool
	}
	var pending []pendingChoice
	eligibleTracks := map[string]bool{}
	for _, candidate := range candidates {
		for _, track := range trackOrder {
			resources := trackResources[track]
			allSatisfied := true
			for _, resource := range resources {
				if !satisfied(candidate, resource, completed) {
					allSatisfied = false
					break
				}
			}
			if allSatisfied {
				coverage[track]++
				continue
			}
			eligible := []string{}
			allAttempted := true
			for _, resource := range resources {
				state := candidate.Resources[resource]
				key := stateKey(candidate.WorkspaceID, candidate.CandidateID, resource)
				if satisfied(candidate, resource, completed) || deferred[key] {
					continue
				}
				if state.State == "unattempted" || state.State == "stale" || state.State == "failed" {
					eligible = append(eligible, resource)
					if !state.Attempted {
						allAttempted = false
					}
				}
			}
			if len(eligible) == 0 {
				continue
			}
			eligibleTracks[track] = true
			pending = append(pending, pendingChoice{
				track:     track,
				position:  candidate.Position,
				id:        candidate.CandidateID,
				candidate: candidate,
				resources: eligible,
				attempted: allAttempted,
			})
		}
	}
	if len(pending) == 0 {
		return nil
	}
	selectedTrack := chooseTrack(coverage, eligibleTracks)
	choices := []pendingChoice{}
	for _, choice := range pending {
		if choice.track == selectedTrack {
			choices = append(choices, choice)
		}
	}
	sort.SliceStable(choices, func(i, j int) bool {
		if choices[i].attempted != choices[j].attempted {
			return !choices[i].attempted
		}
		if choices[i].position != choices[j].position {
			return choices[i].position < choices[j].position
		}
		return choices[i].id < choices[j].id
	})
	choice := choices[0]
	return &Decision{
		WorkspaceID: choice.candidate.WorkspaceID,
		CandidateID: choice.candidate.CandidateID,
		NCP:         choice.candidate.NCP,
		Track:       choice.track,
		Resources:   choice.resources,
	}
}

func candidatesFor(fixture *Fixture, workspace string) []Candidate {
	result := []Candidate{}
	for _, candidate := range fixture.Candidates {
		if candidate.WorkspaceID == workspace {
			result = append(result, candidate)
		}
	}
	return result
}

func setResource(fixture *Fixture, candidateID int, resource string, value Resource) {
	for index := range fixture.Candidates {
		if fixture.Candidates[index].CandidateID == candidateID {
			fixture.Candidates[index].Resources[resource] = value
			return
		}
	}
}

func drain(fixture *Fixture) [][]any {
	failOnce := map[string]bool{}
	for _, failure := range fixture.FailOnce {
		failOnce[fmt.Sprintf("%d|%s", failure.CandidateID, failure.Resource)] = true
	}
	failedOnce := map[string]bool{}
	trace := [][]any{}
	session := 1
	for {
		deferred := map[string]bool{}
		completed := map[string]bool{}
		yieldedFocus := false
		sessionFailure := false
		for {
			var chosen *Decision
			focused := false
			if fixture.ActiveWorkspace != "" && fixture.FocusedCandidateID != nil && !yieldedFocus {
				for _, candidate := range fixture.Candidates {
					if candidate.CandidateID == *fixture.FocusedCandidateID {
						chosen = selectWorkspace([]Candidate{candidate}, deferred, completed)
						focused = chosen != nil
						break
					}
				}
			}
			if chosen == nil && fixture.ActiveWorkspace != "" {
				chosen = selectWorkspace(
					candidatesFor(fixture, fixture.ActiveWorkspace),
					deferred,
					completed,
				)
			}
			if chosen == nil {
				for _, workspace := range fixture.WorkspaceRecencyOrder {
					if workspace == fixture.ActiveWorkspace {
						continue
					}
					chosen = selectWorkspace(
						candidatesFor(fixture, workspace),
						deferred,
						completed,
					)
					if chosen != nil {
						break
					}
				}
			}
			if chosen == nil {
				break
			}

			outcomes := []string{}
			focusedFailed := false
			for _, resource := range chosen.Resources {
				failureKey := fmt.Sprintf("%d|%s", chosen.CandidateID, resource)
				next := Resource{State: "empty", Attempted: true}
				if failOnce[failureKey] && !failedOnce[failureKey] {
					failedOnce[failureKey] = true
					next.State = "failed"
					deferred[stateKey(chosen.WorkspaceID, chosen.CandidateID, resource)] = true
					outcomes = append(outcomes, resource+":failed")
					sessionFailure = true
					focusedFailed = true
				} else {
					completed[stateKey(chosen.WorkspaceID, chosen.CandidateID, resource)] = true
					outcomes = append(outcomes, resource+":empty")
				}
				setResource(fixture, chosen.CandidateID, resource, next)
			}
			if focused && focusedFailed {
				yieldedFocus = true
			}
			trace = append(trace, []any{
				session,
				chosen.WorkspaceID,
				chosen.CandidateID,
				chosen.NCP,
				chosen.Track,
				chosen.Resources,
				outcomes,
			})
		}
		if !sessionFailure {
			break
		}
		session++
		if session > 8 {
			panic("unexpected retry loop")
		}
	}
	return trace
}

func main() {
	corpus := flag.String("corpus", "../corpus.json", "fixture path")
	hold := flag.Float64("hold-seconds", 0, "seconds to remain idle after drain")
	quiet := flag.Bool("quiet", false, "suppress trace")
	flag.Parse()

	data, err := os.ReadFile(*corpus)
	if err != nil {
		panic(err)
	}
	var fixture Fixture
	if err := json.Unmarshal(data, &fixture); err != nil {
		panic(err)
	}
	trace := drain(&fixture)
	if !*quiet {
		encoded, err := json.Marshal(trace)
		if err != nil {
			panic(err)
		}
		fmt.Println(string(encoded))
	}
	if *hold > 0 {
		time.Sleep(time.Duration(*hold * float64(time.Second)))
	}
}
