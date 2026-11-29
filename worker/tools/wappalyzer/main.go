package main

import (
  "encoding/json"
  "fmt"
  "net/http"
  "os"
  "sort"

  wappalyzer "github.com/projectdiscovery/wappalyzergo"
)

type payload struct {
  Headers map[string][]string `json:"headers"`
  Body string `json:"body"`
}

func main() {
  if len(os.Args) != 3 {
    fmt.Fprintln(os.Stderr, "usage: wappalyzergo <input.json> <output.json>")
    os.Exit(2)
  }
  raw, err := os.ReadFile(os.Args[1])
  if err != nil { fail(err) }
  var in payload
  if err = json.Unmarshal(raw, &in); err != nil { fail(err) }
  headers := http.Header{}
  for name, values := range in.Headers { for _, value := range values { headers.Add(name, value) } }
  client, err := wappalyzer.New()
  if err != nil { fail(err) }
  matches := client.Fingerprint(headers, []byte(in.Body))
  names := make([]string, 0, len(matches))
  for name := range matches { names = append(names, name) }
  sort.Strings(names)
  output := map[string]any{
    "schema_version": "1.0.0",
    "engine": "wappalyzergo",
    "technologies": names,
    "confidence": "candidate_unverified",
    "limitations": []string{"Passive fingerprint match only; findings require analyst verification."},
  }
  encoded, err := json.MarshalIndent(output, "", "  ")
  if err != nil { fail(err) }
  if err = os.WriteFile(os.Args[2], encoded, 0600); err != nil { fail(err) }
}

func fail(err error) {
  fmt.Fprintln(os.Stderr, err)
  os.Exit(1)
}
