// ============================================================================
// GLEIF Obligor Lookup  (Power Query / M)
//
// Reads a CSV of obligors and enriches each row with data from the GLEIF
// public API (https://api.gleif.org, free, no auth required):
//   - Matched legal name
//   - LEI (Legal Entity Identifier)
//   - Confidence label (Exact / High / Medium / Low / No match)
//   - Jurisdiction
//   - Entity status (ACTIVE / INACTIVE)
//   - Ultimate parent LEI
//   - Ultimate parent legal name
//   - Notes (any caveats)
//
// SETUP
//   1. In Excel: Data > Get Data > From Other Sources > Blank Query
//      In Power BI: Home > Transform Data > New Source > Blank Query
//   2. View > Advanced Editor, paste this entire file, click Done.
//   3. Update InputPath to point to your obligor CSV.
//   4. Update ObligorColumn to the column header in that CSV that holds
//      the obligor name (default: "Obligor").
//   5. Click Refresh / Close & Load.
//
// PERFORMANCE
//   The script makes up to two API calls per obligor (name search +
//   ultimate-parent lookup). 1,200 obligors typically take 15-30 minutes.
//   If you hit a rate limit, split the input CSV into smaller batches.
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

    // Jaccard similarity over word tokens of two normalized names.
    Similarity = (a as text, b as text) as number =>
        let
            aw    = List.Distinct(List.Select(Text.Split(a, " "), each _ <> "")),
            bw    = List.Distinct(List.Select(Text.Split(b, " "), each _ <> "")),
            inter = List.Count(List.Intersect({aw, bw})),
            union = List.Count(List.Union({aw, bw}))
        in
            if union = 0 then 0 else inter / union,

    // Confidence bucket based on normalized-name comparison.
    ConfidenceLabel = (input as nullable text, matched as nullable text) as text =>
        let
            ni    = NormalizeName(input),
            nm    = NormalizeName(matched),
            score = Similarity(ni, nm)
        in
            if matched = null then "No match"
            else if ni = nm   then "Exact"
            else if score >= 0.8 then "High"
            else if score >= 0.5 then "Medium"
            else if score >  0   then "Low"
            else                      "Low",

    // GLEIF fulltext name search. Returns the first record or null.
    SearchLei = (name as text) as nullable record =>
        let
            raw = try Web.Contents(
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

    // GLEIF ultimate-parent lookup for a given LEI. Returns null on 404.
    GetUltimateParent = (lei as text) as nullable record =>
        let
            response = Web.Contents(
                "https://api.gleif.org",
                [
                    RelativePath          = "api/v1/lei-records/" & lei & "/ultimate-parent",
                    ManualStatusHandling  = {404}
                ]
            ),
            status = Value.Metadata(response)[Response.Status]?,
            json   = if status = 404 then null
                     else try Json.Document(response) otherwise null,
            data   = if json = null then null else Record.FieldOrDefault(json, "data", null)
        in
            data,

    // Safe accessor for nested record fields.
    Get = (rec as nullable record, path as list) as any =>
        List.Accumulate(path, rec, (acc, key) =>
            if acc = null then null
            else if Value.Is(acc, type record) then Record.FieldOrDefault(acc, key, null)
            else null),

    // Enrich one obligor.
    EmptyRow = [
        MatchedName        = null, LEI                = null, Confidence        = "No match",
        Jurisdiction       = null, EntityStatus       = null,
        UltimateParentLEI  = null, UltimateParentName = null,
        Notes              = null
    ],

    Enrich = (obligor as nullable text) as record =>
        if obligor = null or Text.Trim(obligor) = ""
        then EmptyRow & [Notes = "Empty input"]
        else
            let
                hit = try SearchLei(Text.Trim(obligor)) otherwise null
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
                    {"MatchedName", "LEI", "Confidence", "Jurisdiction", "EntityStatus",
                     "UltimateParentLEI", "UltimateParentName", "Notes"},
                    {"MatchedName", "LEI", "Confidence", "Jurisdiction", "EntityStatus",
                     "UltimateParentLEI", "UltimateParentName", "Notes"}
                 ),
    Typed      = Table.TransformColumnTypes(Expanded, {
                    {"MatchedName",        type text},
                    {"LEI",                type text},
                    {"Confidence",         type text},
                    {"Jurisdiction",       type text},
                    {"EntityStatus",       type text},
                    {"UltimateParentLEI",  type text},
                    {"UltimateParentName", type text},
                    {"Notes",              type text}
                 })
in
    Typed
