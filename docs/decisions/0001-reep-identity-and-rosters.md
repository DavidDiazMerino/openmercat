# 0001 - Reep Identity And Active Rosters

Date: 2026-05-04

## Decision

OpenMercat stores both Reep's `reep_id` and Wikidata's `key_wikidata`, but `players.qid_wikidata` remains `NOT NULL UNIQUE` for v1 because the product decision is that no player exists in OpenMercat without a Wikidata QID.

## Current Reep Reality

Current Reep documentation defines `reep_id` as its stable canonical key and exposes Wikidata QIDs as provider mappings via `key_wikidata`. It is an identity register, not a guaranteed source of active squad membership by league.

## Consequence

Reep import can establish canonical identity and provider crosswalks. The final Phase 0 target set of roughly 2500 active players in the five big leagues must be derived from a roster source, most likely FBref standard squad tables or Transfermarkt squad pages, then resolved through Reep.

Until that roster step exists, importer logic must not treat "all Reep players with QID" as the OpenMercat v1 player universe.
