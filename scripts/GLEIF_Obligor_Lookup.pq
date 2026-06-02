// ============================================================================
// GLEIF Obligor Lookup  (Power Query / M)
//
// Reads a CSV of obligors and enriches each row with data from the GLEIF
// public API (https://api.gleif.org, free, no auth required):
//   - Matched legal name
//   - LEI (Legal Entity Identifier)
//   - Confidence label (Exact / High / Medium / Low / No match)
//   - Match source (Fulltext / Fuzzy)
//   - Jurisdiction
//   - Entity status (ACTIVE / INACTIVE)
//   - Ultimate parent LEI
//   - Ultimate parent legal name
//   - Notes (any caveats)
//
// SEARCH STRATEGY
//   For each obligor we try two GLEIF search endpoints and keep the best
//   scoring result:
//     1. filter[fulltext]      - strict, but precise when names are clean.
//     2. fuzzycompletions      - tolerant of word order, typos, abbreviations.
//                                This is what the lei-lookup.com and
//                                search.gleif.org search boxes use.
//   The fuzzy pass is only invoked when the fulltext result is "Low" or
//   "No match" -- Medium / High / Exact hits skip the extra calls.
//
// SETUP
//   1. In Excel:    Data > Get Data > From Other Sources > Blank Query
//      In Power BI: Home > Transform Data > New Source > Blank Query
//   2. View > Advanced Editor, paste this entire file, click Done.
//   3. Update InputPath to point to your obligor CSV.
//   4. Update ObligorColumn to the column header in that CSV that holds
//      the obligor name (default: "Obligor").
//   5. Click Refresh / Close & Load.
//
// PERFORMANCE
//   2-4 API calls per obligor depending on how clean the input names are.
//   1,200 obligors typically take 15-40 minutes. If you hit rate limits,
//   split the input CSV into smaller batches.
//
// PRIVACY
//   Power Query will prompt for the privacy level of api.gleif.org the
//   first time it runs. Set it to Public (or disable Privacy Levels under
//   File > Options > Current File > Privacy) so it can combine the local
//   CSV with the web source.
// ============================================================================

let
    // ----- USER SETTINGS --------------------------------------------------
    InputPath      = "C:\path\to\obligors.csv",
    ObligorColumn  = "Obligor",

    // ----- Helpers --------------------------------------------------------

    // Strip punctuation, common entity suffixes, leading "THE", collapse spaces.
    NormalizeName = (name as nullable text) as text =>
        let
            s         = if name = null then "" else Text.Upper(Text.Trim(name)),
            stripped  = Text.Select(s, {"A".."Z", "0".."9", " "}),
            collapsed = Text.Combine(List.Select(Text.Split(stripped, " "), each _ <> ""), " "),
            suffixes  = {" INCORPORATED", " CORPORATION", " COMPANY", " LIMITED", " HOLDINGS",
                         " GROUP", " INC", " CORP", " CO", " LTD", " LLC", " LLP", " PLC",
                         " SA", " AG", " GMBH", " NV", " BV", " AB", " OY", " AS", " SPA",
                         " SRL", " PTY", " KK"},
            stripped2 = List.Accumulate(suffixes, collapsed, (acc, suf) =>
                if Text.EndsWith(acc, suf)
                then Text.Trim(Text.Start(acc, Text.Length(acc) - Text.Length(suf)))
                else acc),
            final     = if Text.StartsWith(stripped2, "THE ") then Text.Range(stripped2, 4) else stripped2
        in
            final,

    // Numeric similarity 0..1: Jaccard on word tokens of normalized names.
    Score = (input as nullable text, matched as nullable text) as number =>
        let
            a     = NormalizeName(input),
            b     = NormalizeName(matched),
            aw    = List.Distinct(List.Select(Text.Split(a, " "), each _ <> "")),
            bw    = List.Distinct(List.Select(Text.Split(b, " "), each _ <> "")),
            inter = List.Count(List.Intersect({aw, bw})),
            union = List.Count(List.Union({aw, bw})),
            jacc  = if union = 0 then 0 else inter / union,
            // Boost when normalized strings are identical so "Apple" beats
            // "Apple Bank" against input "Apple Inc.".
            exact = if a <> "" and a = b then 1 else 0
        in
            List.Max({jacc, exact}),

    ConfidenceLabel = (input as nullable text, matched as nullable text) as text =>
        let
            s = Score(input, matched)
        in
            if matched = null    then "No match"
            else if s >= 1       then "Exact"
            else if s >= 0.8     then "High"
            else if s >= 0.5     then "Medium"
            else                      "Low",

    // Safe accessor for nested record fields.
    Get = (rec as nullable record, path as list) as any =>
        List.Accumulate(path, rec, (acc, key) =>
            if acc = null then null
            else if Value.Is(acc, type record) then Record.FieldOrDefault(acc, key, null)
            else null),

    // ----- GLEIF API calls -----------------------------------------------

    // Strict fulltext search. Returns a single lei-record or null.
    SearchFulltext = (name as text) as nullable record =>
        let
            raw  = try Web.Contents(
                "https://api.gleif.org",
                [
                    RelativePath = "api/v1/lei-records",
                    Query        = [
                        #"filter[fulltext]" = name,
                        #"page[size]"       = "1"
                    ]
                ]
            ) otherwise null,
            json  = if raw = null then null else try Json.Document(raw) otherwise null,
            data  = if json = null then null else Record.FieldOrDefault(json, "data", null),
            first = if data = null or List.Count(data) = 0 then null else data{0}
        in
            first,

    // Fuzzy completions on legal name. Returns a list of suggestion records,
    // each shaped {Name, LEI}. Up to 5 suggestions. Empty list if none.
    SearchFuzzy = (name as text) as list =>
        let
            raw  = try Web.Contents(
                "https://api.gleif.org",
                [
                    RelativePath = "api/v1/fuzzycompletions",
                    Query        = [
                        field   = "entity.legalName",
                        q       = name
                    ]
                ]
            ) otherwise null,
            json = if raw = null then null else try Json.Document(raw) otherwise null,
            data = if json = null then {} else Record.FieldOrDefault(json, "data", {}),
            top  = List.FirstN(data, 5),
            mapped = List.Transform(top, (item) =>
                let
                    n   = Get(item, {"attributes", "value"}),
                    // relationships.lei-records.data can be a record or a list
                    rel = Get(item, {"relationships", "lei-records", "data"}),
                    leiId =
                        if rel = null then null
                        else if Value.Is(rel, type record) then Record.FieldOrDefault(rel, "id", null)
                        else if Value.Is(rel, type list) and List.Count(rel) > 0 then Record.FieldOrDefault(rel{0}, "id", null)
                        else null
                in
                    [Name = n, LEI = leiId]),
            // Drop suggestions missing an LEI (rare but possible).
            cleaned = List.Select(mapped, each [LEI] <> null)
        in
            cleaned,

    // Fetch a full lei-record by LEI. Returns null on miss.
    FetchLeiRecord = (lei as text) as nullable record =>
        let
            response = Web.Contents(
                "https://api.gleif.org",
                [
                    RelativePath         = "api/v1/lei-records/" & lei,
                    ManualStatusHandling = {404}
                ]
            ),
            status = Value.Metadata(response)[Response.Status]?,
            json   = if status = 404 then null
                     else try Json.Document(response) otherwise null,
            data   = if json = null then null else Record.FieldOrDefault(json, "data", null)
        in
            data,

    // Ultimate parent for a given LEI. Returns null on 404 (none reported).
    GetUltimateParent = (lei as text) as nullable record =>
        let
            response = Web.Contents(
                "https://api.gleif.org",
                [
                    RelativePath         = "api/v1/lei-records/" & lei & "/ultimate-parent",
                    ManualStatusHandling = {404}
                ]
            ),
            status = Value.Metadata(response)[Response.Status]?,
            json   = if status = 404 then null
                     else try Json.Document(response) otherwise null,
            data   = if json = null then null else Record.FieldOrDefault(json, "data", null)
        in
            data,

    // ----- Best-match driver ----------------------------------------------

    // Try fulltext first; if confidence < High, also try fuzzycompletions
    // and pick whichever scores higher. Returns a record:
    //   [Hit = lei-record or null, Source = "Fulltext" | "Fuzzy" | "None"]
    FindBestMatch = (obligor as text) as record =>
        let
            ftHit       = try SearchFulltext(obligor) otherwise null,
            ftName      = if ftHit = null then null else Get(ftHit, {"attributes", "entity", "legalName", "name"}),
            ftScore     = if ftHit = null then 0 else Score(obligor, ftName),

            // Only fall back to fuzzy when the fulltext result is Low or No match.
            // Medium / High / Exact (score >= 0.5) skip the extra calls.
            needsFuzzy  = ftScore < 0.5,

            // Fuzzy pass: only when fulltext didn't give us a confident match.
            fuzzyList   = if needsFuzzy then try SearchFuzzy(obligor) otherwise {} else {},
            // Score each suggestion by its returned name.
            scored      = List.Transform(fuzzyList, (s) => [LEI = s[LEI], Name = s[Name], S = Score(obligor, s[Name])]),
            sorted      = List.Sort(scored, each -_[S]),
            topFuzzy    = if List.Count(sorted) = 0 then null else sorted{0},
            fuzzyScore  = if topFuzzy = null then 0 else topFuzzy[S],

            // Materialise the fuzzy candidate as a full lei-record only if it
            // beats fulltext (avoids an extra API call otherwise).
            fuzzyHit    =
                if topFuzzy <> null and fuzzyScore > ftScore
                then try FetchLeiRecord(topFuzzy[LEI]) otherwise null
                else null,

            chosen =
                if fuzzyHit <> null   then [Hit = fuzzyHit, Source = "Fuzzy"]
                else if ftHit <> null then [Hit = ftHit,    Source = "Fulltext"]
                else                       [Hit = null,     Source = "None"]
        in
            chosen,

    // ----- Per-row enrichment ---------------------------------------------

    EmptyRow = [
        MatchedName        = null, LEI                = null, Confidence        = "No match",
        MatchSource        = null, Jurisdiction       = null, EntityStatus      = null,
        UltimateParentLEI  = null, UltimateParentName = null,
        Notes              = null
    ],

    Enrich = (obligor as nullable text) as record =>
        if obligor = null or Text.Trim(obligor) = ""
        then EmptyRow & [Notes = "Empty input"]
        else
            let
                best = FindBestMatch(Text.Trim(obligor)),
                hit  = best[Hit]
            in
                if hit = null then EmptyRow & [Notes = "No GLEIF match"]
                else
                    let
                        legalName  = Get(hit, {"attributes", "entity", "legalName", "name"}),
                        lei        = Get(hit, {"attributes", "lei"}),
                        juris      = Get(hit, {"attributes", "entity", "jurisdiction"}),
                        status     = Get(hit, {"attributes", "entity", "status"}),
                        parent     = if lei = null then null else try GetUltimateParent(lei) otherwise null,
                        parentLei  = if parent = null then lei       else Get(parent, {"attributes", "lei"}),
                        parentName = if parent = null then legalName else Get(parent, {"attributes", "entity", "legalName", "name"}),
                        note       = if parent = null then "No ultimate parent reported (self)" else null
                    in
                        [
                            MatchedName        = legalName,
                            LEI                = lei,
                            Confidence         = ConfidenceLabel(obligor, legalName),
                            MatchSource        = best[Source],
                            Jurisdiction       = juris,
                            EntityStatus       = status,
                            UltimateParentLEI  = parentLei,
                            UltimateParentName = parentName,
                            Notes              = note
                        ],

    // ----- Pipeline -------------------------------------------------------
    Source     = Csv.Document(
                    File.Contents(InputPath),
                    [Delimiter = ",", Encoding = 65001, QuoteStyle = QuoteStyle.Csv]
                 ),
    Promoted   = Table.PromoteHeaders(Source, [PromoteAllScalars = true]),
    Buffered   = Table.Buffer(Promoted),
    Enriched   = Table.AddColumn(Buffered, "Enrichment", each Enrich(Record.Field(_, ObligorColumn))),
    Expanded   = Table.ExpandRecordColumn(
                    Enriched, "Enrichment",
                    {"MatchedName", "LEI", "Confidence", "MatchSource", "Jurisdiction", "EntityStatus",
                     "UltimateParentLEI", "UltimateParentName", "Notes"},
                    {"MatchedName", "LEI", "Confidence", "MatchSource", "Jurisdiction", "EntityStatus",
                     "UltimateParentLEI", "UltimateParentName", "Notes"}
                 ),
    Typed      = Table.TransformColumnTypes(Expanded, {
                    {"MatchedName",        type text},
                    {"LEI",                type text},
                    {"Confidence",         type text},
                    {"MatchSource",        type text},
                    {"Jurisdiction",       type text},
                    {"EntityStatus",       type text},
                    {"UltimateParentLEI",  type text},
                    {"UltimateParentName", type text},
                    {"Notes",              type text}
                 })
in
    Typed
