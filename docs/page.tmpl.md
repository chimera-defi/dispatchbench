<header class="head">
<p class="ds-kicker">Benchmark · __BENCHMARK_DATES__</p>
<h1>DispatchBench: which model should a coding task go to?</h1>
<p class="small muted">Dollar amounts are USD unless marked CA$.</p>
</header>
<div class="contents">
<nav class="toc" aria-label="Contents" tabindex="0"><a href="#winner">Winner</a><a href="#pareto">Cost vs accuracy</a><a href="#results">Results</a><a href="#fail">Where they fail</a><a href="#pipes">Pipelines</a><a href="#equiv">Codex vs Claude</a><a href="#astra63">GPT-6.3</a><a href="#gpt62">GPT-6.2</a><a href="#gemini">Gemini</a><a href="#grok">Other models</a><a href="ergo.html">Ergo-1.0 page</a><a href="#extras">Other measures</a><a href="#fair">Whose bench?</a><a href="#interesting">Interesting findings</a><a href="#conclusion">Conclusion</a><a href="#method">How it was run</a><a href="#problems">Problems: try them yourself</a><a href="#tokens">Baseline input tokens</a><a href="#limits">Limitations</a><a href="#notes">Code quality and evidence</a><a href="#credits">Credits</a></nav>
</div>
<section class="verdict" id="winner">
<h2 class="eyebrow"><span class="num"></span>WINNER</h2>
<p class="small winner-context">LeetCode-style problems, written fresh for this bench.</p>
{{w_picks}}
<p class="winner-checks">{{winner_checks}}</p>
<details class="small"><summary>Picks, cheapest matches and model names</summary>
<p class="small muted">{{winner_claude_to_codex}}</p>
<p class="small muted">{{winner_codex_to_claude}}</p>
<p>{{winner_pool}}</p>
<p class="small">{{winner_not_eligible}}</p>
<p>{{winner_intro}}</p>
<p>{{winner_price}}</p>
<p class="small">Against haiku-high, sol61-high takes {{s61h_hh_t}} the time and ~{{s61h_hh_c}} the $ per pass. ⚡ makes that {{s61f_hh_t}} the time at ~{{s61f_hh_c}} the $.</p>
{{w_winner}}
<details class="small names"><summary>Model names</summary>
<ul class="tight small">
<li>Config = one model at one effort level, e.g. haiku-low.</li>
<li>Claude models: haiku, sonnet and opus.</li>
<li>Codex models: luna, sol, astra and terra (OpenAI).</li>
<li>Suffix = effort: low / medium / high / xhigh (a step above high) / ultra (a step above xhigh, GPT-6.2 and GPT-6.3).</li>
<li>{{model_names}}.</li>
<li>Grok, Devin, Ergo, the open-weights models, SubQ, Hetzner and Inkling are named in their own sections.</li>
</ul>
</details>
</details>
</section>
<section id="pareto">
<h2><span class="num"></span>Cost vs accuracy</h2>
<p class="small">The cheapest luna configs cost less but miss about {{cheap_miss_words}}.</p>
<span id="explore"></span>
{{w_explorer}}
</section>
<section id="results">
<h2><span class="num"></span>Results</h2>
<p class="small">Verdicts: {{verdict_key}}</p>
<p class="small"><a href="#price-speed">Jump to the all-model price and speed comparison</a>.</p>
<p class="small">{{hetzner_timing_note}}</p>
{{w_short_table}}
<details><summary>Calls not measured</summary>
<p>{{cut_rule}}</p>
{{table:calls_not_measured}}
<ul class="tight small">
<li>{{cut_stop_reason}}</li>
<li>{{cut_retries}}</li>
<li>{{cut_price_basis}}</li>
<li>{{cut_ergo_rerun}}</li>
</ul>
</details>
<details><summary>Intervals and slow-call time</summary>
{{w_full_table}}
<p class="small">Tries = passes out of finished calls. The interval is over problems, so rows with few tries can share a bound.</p>
</details>
<div class="chart floor"><h3>Codex fast mode</h3>{{w_fast}}</div>
<p class="small">{{fast_unmatched_short}}</p>
<details><summary>Reading the tables</summary>
<ul class="tight small">
<li>Pass rate: single attempts passing every hidden function test.</li>
<li>Repo tasks require task completion, including visible and hidden tests.</li>
<li>Slow-call time: {{p90_percent}} of calls finished within this time.</li>
<li>Calls in flight (or calls at once) = how many calls ran at the same time. More at once can slow each call.</li>
<li>{{ci_level}} intervals resample whole problems.</li>
<li>† marks configs added after seeing results.</li>
<li>Claude $ counts only Claude's share; pipeline rows split costs.</li>
<li>Codex prices estimate tokens at list rates; subscriptions consume quota.</li>
<li>Fast-mode estimates use {{fm_mult}} list price.</li>
<li>Sort headers within each group. <a href="#notation">Symbols: Notation.</a></li>
</ul>
<h4>Retest set</h4>
<ul class="tight small">
<li>{{set_label_title}} = the {{n_rescue_problems}} problems a cheap luna config missed. Its single-model rows reuse earlier attempts.</li>
</ul>
<h4>Fast mode</h4>
<ul class="tight small">
<li>The model and effort stay the same. sol61-high ⚡ and astra-medium ⚡ passed every main-ladder and L7 try; terra61 ⚡ has misses (see Terra61 at priority tier).</li>
</ul>
{{w_result_notes}}
</details>
<h3 id="price-speed">All models in the price and speed comparison</h3>
<p class="small">{{price_speed_toks_note}} {{price_speed_ceiling_note}}</p>
<p class="small">{{ergo_basis}} Pass rates use finished calls only. Seconds, token speeds, output tokens and list-price dollars per task cover the main ladder and include cut calls. See the Ergo page for <a href="ergo.html#fit-and-failure-mode">model fit and failure modes</a> and <a href="ergo.html#price-sources">price sources and subscription assumptions</a>.</p>
{{w_price_speed_chart}}
<p class="small muted price-speed-scroll-hint">Scroll sideways to see every column.</p>
<div class="price-speed-table">
{{table:price_speed}}
</div>
</section>
<section id="fail">
<h2><span class="num"></span>Where they fail</h2>
<script type="application/json" id="data">__DATA__</script>
<p class="small">{{worst_failure}}.</p>
<p class="small">Cells show passed/attempted; dashes mean untested. Scroll sideways for more configs.</p>
{{w_grid}}
<ul class="tight small">
<li>p04 taller_within (L2): luna-low, luna-medium and luna-low-bare each passed only {{p04_passes}} of {{repeats}} tries.</li>
<li>haiku-low never gave a wrong answer.</li>
<li>Main-ladder misses: {{hl_main_timeouts}} timeouts and {{hl_main_crashes}} crash.</li>
<li>Its {{l7_hl_fail}} L7 misses were timeouts.</li>
</ul>
</section>
<section id="pipes">
<h2><span class="num"></span>Pipelines</h2>
<p class="small">A pipeline chains generation, sample checks, and optional repair.</p>
<p class="small">Bars show passes. Labels show price and median time.</p>
<div class="chart floor">{{w_pipes}}</div>
<ul class="tight small">
<li>→H fail: Haiku repairs only failed samples. →H all: Haiku checks every answer.</li>
<li>Sample checks can miss bad answers; they aren't hidden-test guarantees.</li>
<li>⚡ rows reuse cached fast-mode answers. Other pipelines made fresh calls.</li>
<li>The router passed {{router_k}} on held-out repeats.</li>
<li>Its cost was ~{{router_share}} of haiku-high's cost per pass.</li>
</ul>
<details class="small"><summary>Scope</summary>
<ul class="tight small">
<li>{{fast_pipeline_note}}</li>
<li>Router: for each main-ladder problem, the cheapest config that passed on tries {{router_fit}}; scored on tries {{router_held}}.</li>
</ul>
</details>
</section>
<section id="equiv">
<h2><span class="num"></span>Codex vs Claude</h2>
<p class="small">See the <a href="#fair">luna-low harness comparison</a> before attributing small gaps across CLIs to the models.</p>
<p class="small">Matches use the cheapest other-vendor config passing at least as often.</p>
<p><b>{{equiv_takeaway}}</b></p>
<p class="small">{{equiv_noise}}</p>
{{table:equiv_all}}
<p class="small">All rows use the main ladder. Passing equally often doesn't establish equal skill.</p>
<p class="small">{{equiv_terra_note}}</p>
<h3>Terra61 at priority tier (exploratory)</h3>
<ul class="tight small">
<li>{{terra_priority_noise}}</li>
<li>{{terra_priority_speed}}</li>
<li>{{terra_priority_l7}}</li>
<li>{{terra_priority_repo}}</li>
<li>{{terra_priority_p04}}</li>
<li>{{terra_priority_cost}}</li>
</ul>
<details class="small"><summary>Why Terra was run, and the fast-mode trigger</summary>
<ul class="tight small">
<li>{{terra_question}}</li>
<li>{{terra_trigger}}</li>
</ul>
</details>
</section>
<section id="astra63">
<h2><span class="num"></span>GPT-6.3 Astra with a one-minute deadline</h2>
<p><b>{{deadline_answer}}</b></p>
<p>On {{deadline_date}} we added “{{deadline_prompt}}” to each Python problem. We ran each effort once per problem on the standard tier and also ran high once in fast mode (⚡).</p>
{{table:deadline}}
<p class="small">Earlier medians use the first attempt on the same problems, effort and tier on {{deadline_previous}}, without a deadline. A dash means no matching run. Conditions varied between days, so the difference cannot be attributed to the prompt alone.</p>
<details class="small"><summary>Seconds by problem and how we set the deadline</summary>
<p>{{deadline_method}}</p>
{{table:deadline_tasks}}
</details>
</section>
<section id="gpt62">
<h2><span class="num"></span>GPT-6.2</h2>
<p class="small">{{gpt62_for}}</p>
<p><b>{{gpt62_verdict}}</b></p>
<ul class="tight small">
<li>{{gpt62_lead}}</li>
<li>{{gpt62_vs_sol61}}</li>
<li>{{gpt62_astra_cost}}</li>
</ul>
{{table:gpt62_summary}}
<details class="small"><summary>Calls at once, and spend</summary>
<ul class="tight small">
<li>{{gpt62_load}}</li>
<li>{{gpt62_spend}}</li>
</ul>
</details>
</section>
<section id="gemini">
<h2><span class="num"></span>Gemini</h2>
<p class="small">{{agy_for}}</p>
<p><b>{{agy_answer}}</b></p>
{{w_gemini}}
<ul class="tight">
<li>{{agy_b_pick}}</li>
<li>{{agy_b_fast}}</li>
<li>{{agy_b_neon}}</li>
<li>{{agy_b_flash}}</li>
<li>{{agy_b_l7}}</li>
</ul>
{{table:agy_summary}}
<p class="small">{{agy_lead}}</p>
<details class="small"><summary>How the Gemini rows were run</summary>
<ul class="tight small">
<li>{{agy_stops}}</li>
<li>{{agy_round1}}</li>
<li>{{agy_round2}}</li>
<li>{{agy_round3}}</li>
<li>{{agy_round4}}</li>
<li>{{agy_quota_note}}</li>
<li>{{agy_other_pool}}</li>
</ul>
</details>
<h3 id="astra-neon">Codex Astra against Gemini Neon</h3>
<p class="small">{{astra_neon_for}}</p>
<p><b>{{astra_neon_answer}}</b></p>
{{table:astra_neon}}
<ul class="tight small">
<li>{{astra_neon_b1}}</li>
<li>{{astra_neon_b2}}</li>
<li>{{astra_neon_b3}}</li>
</ul>
<details class="small"><summary>Stalled Astra calls, effort labels and scope</summary>
<ul class="tight small">
<li>{{astra_neon_stalls}}</li>
<li>{{astra_neon_b4}}</li>
<li>{{astra_neon_note}}</li>
</ul>
</details>
</section>

<section id="grok">
<h2 id="grok-and-devin"><span class="num"></span>Other models</h2>
{{w_grok_summary}}
<p class="small">See the <a href="#fair">luna-low harness comparison</a> before attributing small gaps across CLIs to the models.</p>
<details class="small"><summary>Grok comparisons and methods</summary>
{{table:grok_lead}}
<h3>Closest lanes by pass rate</h3>
{{table:grok_full_closest}}
<p class="small">{{grok_full_note}}</p>
<h3>Is Grok better at anything?</h3>
{{table:grok_better}}
<details class="small"><summary>First run (superseded by the full run above)</summary>
<h3>{{grok_first_title}}</h3>
{{table:grok_summary}}
{{table:grok_at_glance}}
<h3>First run: where it got to</h3>
<p class="small">{{grok_key}}</p>
<p class="small">{{grok_reach_note}}</p>
<h3>First run: closest lanes</h3>
{{table:grok_equivalent}}
{{table:grok_selection_note}}
<p>{{grok_match_rule}}</p>
<p class="small">{{grok_scope}}</p>
{{table:grok_verdict}}
</details>
{{table:grok_repository}}
<h3>Grok configs tried</h3>
{{table:grok_catalog}}
</details>
<h3 id="devin">Devin on the free tier</h3>
<p>{{devin_lead}}</p>
<details class="small"><summary>How the Devin rows were run</summary>
<ul class="tight small">
<li>{{devin_why}}</li>
<li>{{devin_bypass}}</li>
<li>{{devin_stage2}}</li>
</ul>
</details>

<h3 id="hetzner">Hetzner free tier</h3>
<p><b>{{hetzner_verdict}}</b></p>
{{table:hetzner_summary}}
<ul class="tight small">
<li><a href="{{hetzner_endpoint}}">{{hetzner_endpoint}}</a> (OpenAI-compatible). {{hetzner_lead}}</li>
<li>{{hetzner_gateway_note}}</li>
<li>{{hetzner_scope}}</li>
</ul>
<h3 id="inkling">{{inkling_name}} on a local CPU and a Colab GPU</h3>
<p>{{inkling_for}}</p>
<p>{{inkling_answer}}</p>
<ul class="tight">
<li>{{inkling_b1}}</li>
<li>{{inkling_b2}}</li>
<li>{{inkling_b3}}</li>
</ul>
{{table:inkling_lanes}}
<details><summary>Cost, Colab and per-task run details</summary>
<p>{{inkling_cpu}}</p>
<p>{{inkling_price}} {{inkling_rate}} {{inkling_fx}} {{inkling_price_pp}} {{inkling_hetzner}}</p>
<p>{{inkling_colab}} {{inkling_colab_quality}}</p>
{{table:inkling_summary}}
<ul class="tight small">
<li>{{inkling_model}}</li>
<li>{{inkling_settings}}</li>
<li>{{inkling_stage_a}}</li>
<li>{{inkling_stage_b}}</li>
<li>{{inkling_stage_c}}</li>
<li>{{inkling_retry_time}}</li>
<li>{{inkling_sec_a}}</li>
<li>{{inkling_sec_b}}</li>
<li>{{inkling_slowest}}</li>
<li>{{inkling_caveat}}</li>
<li>{{inkling_host}}</li>
<li>{{inkling_colab_model}}</li>
<li>{{inkling_colab_price}}</li>
</ul>
</details>
<h3 id="ergo">Amazon Ergo-1.0</h3>
<p>Amazon Ergo-1.0 has its own short page: <a href="ergo.html">Ergo-1.0 on a coding benchmark</a>.</p>
<p class="small">{{review_track}}</p>
</section>
<section class="extras" id="extras">
<h2><span class="num"></span>Other measures</h2>
<h3 id="repo-tasks">Repo tasks</h3>
<p class="small">This chart and its findings cover the original repo comparison. Later Terra, priority and Grok runs use different repeat counts.</p>
<ul class="tight small">
<li>luna-low completed {{ag_hidden_luna_iso_k}} on hidden tests alone.</li>
<li>Its task-complete headline also requires visible tests: {{ag_tc_luna_iso_k}}.</li>
<li>All other configs completed every run.</li>
<li>luna-low failed tests it added itself.</li>
<li>A stricter discount test caught boolean input acceptance. Earlier hidden tests missed that bug.</li>
</ul>
<div class="chart floor">{{w_repo}}</div>
<details class="small"><summary>Repo-task findings</summary>
<p class="small">{{rung_breaks}}. luna-low-bare breaks at {{bare_rung_break}}; see the grid.</p>
<p class="small">Repo tasks, task complete (hidden in brackets): luna-low {{ag_mark_luna_iso}} in the clean-home rerun ({{ag_mark_luna_orig}} in the original run); every other config completed every run. Every task prompt told agents to add tests and that all tests must pass. {{ag_why_red}} Costs ranged from {{ag_luna_low_usd}} to {{ag_astra_medium_usd}} per run; per complete task luna-low costs {{ag_luna_low_upp}} against haiku-low's {{ag_haiku_low_upp}}.</p>
<p class="small">{{t1v2_line}}</p>
{{table:t1_regrade}}
<p class="small"><b>Correction, 2026-10-28.</b> A reader pointed out that "passed every hidden test" hid luna-low's visible-test misses. The headline is now task complete, with the hidden-suite count beside it.</p>
</details>
<details open><summary>Explore tokens, reasoning, and latency</summary>
{{w_any_pair}}
</details>
</section>
<section id="fair">
<h2><span class="num"></span>Whose bench?</h2>
<p class="small">Does a Codex-built bench favour Codex? {{hb_answer}}</p>
{{chart:harness_bias.svg|{{hb_n_problems}} hard problems, {{hb_repeats}} tries each}}
<ul class="tight small">
<li>The one-shot runner allows no tool use (by flag for Claude, by sandbox and instruction for Codex); vendor agent CLIs allow code runs and retries.</li>
<li>luna-low went {{hb_luna_low_change}}.</li>
<li>haiku-low went {{hb_haiku_low_change}}.</li>
<li>haiku-low led on both benches; routing picks stay unchanged.</li>
<li>{{hb_cause}}</li>
<li>The gap moved {{hb_diff_points}} percentage points ({{ci_level}} range {{hb_range_points}}). The point estimate is below the {{hb_bar_points}}-point bias threshold, but the range crosses it. {{hb_uncertainty}}</li>
</ul>
<details class="small"><summary>How the two benches differ</summary>
<h4>The benches</h4>
<ul class="tight small">
<li>{{bench_authorship}}</li>
<li>luna-low ran in Codex CLI, haiku-low in Claude Code: each vendor's cheapest model.</li>
<li>sol61-high was skipped: every try already passed.</li>
</ul>
<h4>What changed</h4>
<ul class="tight small">
<li>Running code cut luna-low's wrong outputs from {{hb_luna_wrong_one}} to {{hb_luna_wrong_agent}}. Crashes fell from {{hb_luna_crash_one}} to {{hb_luna_crash_agent}}.</li>
<li>{{hb_luna_cost}} {{hb_haiku_cost}} Overall, Codex's bench cost {{hb_total_x}} as much per pass.</li>
<li>{{int_harness}}</li>
<li>Luna-low variants B1 and B2 are listed under <a href="#notes">Evidence by config</a>. luna-low-noshell-B1 removes shell context and asks for edge cases first. luna-low-noshell-B2 also asks for a detailed reasoning summary. {{noshell_comparison}}</li>
</ul>
<p class="small">Time per pass = summed call seconds divided by passes.</p>
</details>
<details class="small"><summary>How Codex built its bench</summary>
<ul class="tight small">
<li>gpt-6.1-sol high designed and wrote it.</li>
<li>Its dry runs missed two sandbox bugs. A live call found them; Codex fixed both.</li>
<li>A final "plan and reorient" nudge changed no code.</li>
<li>{{hb_subset}}</li>
<li>We lifted its repeat cap, a {{hb_repeat_cap_lines}}-line change, then ran {{hb_full_calls}} calls.</li>
<li>Repeat-cap change source: <code>{{hb_repeat_cap_source}}</code> (bench/codex_harness.py).</li>
<li>It finished with {{hb_errors}} runner errors and no timeouts, in about {{hb_minutes}} minutes.</li>
</ul>
</details>
</section>
<section id="interesting">
<h2><span class="num"></span>Interesting findings</h2>
<p class="small">For readers who want the surprises, not the routing answer.</p>
<p><b>Newer, dearer or leaner was not always better.</b></p>
<ul class="tight">
<li>{{int_sol}}</li>
<li>{{int_l7}}</li>
<li>{{int_trim}}</li>
</ul>
<details class="small"><summary>More findings</summary>
<ul class="tight small">
<li>{{int_terra}}</li>
<li>{{int_luna}}</li>
<li>{{int_semi}}</li>
<li>{{int_repo}}</li>
<li>How the bench itself moved the results is told once, under <a href="#fair">Whose bench?</a></li>
</ul>
</details>
</section>
<section class="verdict conclusion" id="conclusion">
<h2 class="eyebrow"><span class="num"></span>CONCLUSION</h2>
<p><b>For anyone routing coding tasks: send them to sol61-high ⚡ while Codex quota lasts, and to haiku-high when it is gone.</b></p>
<ol class="tight">
<li>With Codex quota left, send each task to sol61-high ⚡.</li>
<li>Then run the sample tests. If one fails, haiku-low fixes it. {{default_route_scope}}</li>
<li>With Codex quota gone, use haiku-high. It is the cheapest config with no misses.</li>
</ol>
<ul class="tight">
<li>{{terra_low_fast_note}}</li>
<li>If speed matters most and a miss is not acceptable, use sonnet-medium. It takes {{sonnet_medium_med}} s to haiku-high's {{haiku_high_med}} s. sonnet-medium costs {{sm_vs_hh_x}} as much per pass. {{speed_faster_note}}</li>
<li>{{agy_conclusion}}</li>
<li>Don't use luna-low or luna-medium alone: they miss about {{cheap_miss_words}}.</li>
<li>{{hb_conclusion_copy}}</li>
</ul>
</section>
<section class="method" id="method">
<h2><span class="num"></span>How it was run</h2>
<ul class="tight small">
<li>{{method_scope}}</li>
<li>Main ladder: {{n_problems}} problems, {{repeats}} tries each.</li>
<li>L7: {{n_l7}} harder problems, scored separately.</li>
<li>{{set_label_title}}: {{n_rescue_problems}} problems cheap luna configs missed.</li>
<li>Original repo comparison<ul>
<li>Repo tasks: {{n_tasks}} edits, {{agent_repeats}} tries each.</li>
</ul></li>
<li>Later Terra, priority and Grok runs used different numbers of tries per edit.</li>
<li>Hidden tests combine fixed cases, random reference checks, and large inputs.</li>
<li>Function solutions run under the grader's {{d_mem_gb}} GiB memory limit, the same for every lane.</li>
<li>A small gap between two CLIs cannot be put down to the model alone: see <a href="#fair">Whose bench?</a></li>
</ul>
<h3 id="conditions">Where conditions differed</h3>
<p class="small">{{conditions_for}}</p>
<ul class="tight small">
<li>{{tools_note}}</li>
<li>{{stdlib_note}}</li>
<li>{{open_weights_note}}</li>
</ul>
<details class="small"><summary>Run conditions by lane</summary>
<div class="tablewrap">
{{table:lane_conditions}}
</div>
<ul class="tight small">
<li>{{extraction_note}}</li>
<li>{{fast_unmatched}}</li>
<li>Cut calls, stop reasons and re-calls: see <a href="#results">Calls not measured</a> under Results.</li>
</ul>
</details>
<details><summary>Models and versions</summary>
<ul class="tight small"><li>{{versions_claude}}</li><li>{{versions_codex}}</li><li>{{versions_extra}}</li><li>{{versions_later}}</li><li>{{prices_read}}</li></ul>
</details>
{{w_legend}}
<details class="small"><summary>How to read this data: sets, tests, prices, intervals</summary>
<p class="small">Every config (model + effort) got the same new problems and hidden tests. Tool state differed by lane: see Where conditions differed. {{terra_tool_note}}</p>
<ul class="tight small">
<li>{{spend_all}}</li>
<li>{{spend_quota}}</li>
<li>{{spend_tables}} Pilot and appendix arms alone: Claude {{claude_aux_usd}}, Codex {{codex_aux_usd}} ({{codex_pilot_usd}} pilot, {{codex_appendix_usd}} appendix and trim).</li>
<li>{{spend_outside}}</li>
<li>Planted wrong answers must fail the hidden tests. Sample tests = the worked examples the model sees.</li>
<li>Per-config cost totals in the tables and charts leave out the pilot, runner (harness) bias, trim and {{set_label}} pipeline runs; the spend lines above include them.</li>
<li>{{set_label_title}} covers the {{n_rescue_problems}} main-ladder problems. They are the ones that {{rescue_rule}}. They were chosen after the main run. Each config made {{rescue_n}} calls.</li>
<li>The {{ci_level}} range uses {{n_boot}} bootstrap resamples. It shows how much a rerun's pass rate can vary.</li>
<li>Run by Wren, a {{orchestrator}} orchestrator.</li>
</ul>
</details>
</section>
<section id="problems">
<h2><span class="num"></span>Problems: try them yourself</h2>
<p class="small">Fresh problems, ordered by this bench's difficulty rungs.</p>
<p class="small">LeetCode links show analogues; E/M/H badges show our difficulty guesses.</p>
<ul class="tight small">{{w_problems}}</ul>
<ul class="tight small">
<li>Pilot links say "source": those problems come from LeetCode.</li>
<li>Rung and LeetCode difficulty can disagree:<ul>{{badge_disagreement_items}}</ul></li>
</ul>
</section>
<section id="tokens">
<h2><span class="num"></span>Baseline input tokens</h2>
<p class="small">Trimming luna-low's system prompt cuts mean input by {{in_cut}}.</p>
<div class="chart floor">{{w_floor}}</div>
<p class="small">Bars include task text, system prompts, and tool descriptions.</p>
</section>
<section id="limits">
<h2><span class="num"></span>Limitations</h2>
<ul class="tight small">
<li>A small, self-written set gives routing clues, not a general ranking.</li>
<li>LeetCode analogues and public problem sources create contamination risks.</li>
<li>Config additions after seeing results are exploratory, including our picks.</li>
<li>Partial runs aren't directly comparable; inspect coverage before comparing rates.</li>
<li>L7 perfect score: {{l7_bound}}. Its lower confidence bound is only {{l7_lo}}.</li>
<li>Repo tasks require task completion; few tasks cannot establish skill equivalence.</li>
<li>Cache hits can cut estimated Codex cost by {{cache_swing}}.</li>
<li>Times measure CLI wall clock; up to {{lanes}} calls ran concurrently, and lanes differed in calls in flight and day.</li>
<li>Hosted models change. This measures one run in time.</li>
</ul>
<p class="small">Sources: <a href="https://github.com/chimera-defi/dispatchbench">code, problems, raw results, and full report</a>.</p>
<details class="small"><summary>What could mislead</summary>
<ul class="tight">
<li>Original repo comparison<ul>
<li>Repo tasks: luna-low: {{ag_mark_luna_iso}} in the clean-home rerun and every other config completes every run. With {{n_tasks}} tasks × {{agent_repeats}} repeats = {{ag_n}} runs per config they cannot rule out skill differences.</li>
</ul></li>
<li>Paired gaps of {{nosep_gap}} points or less showed no separation; {{sep_gap}}-point gaps did.</li>
<li><code>PLAN.md</code> was committed before the main run; a same-day pilot came first.</li>
<li>{{n_exploratory}} configs were added after seeing the main-run results (†). These include the haiku-high and sol61-high picks:<ul>{{exploratory_items}}</ul></li>
<li>Codex needed our help to build its bench: <a href="#fair">see Whose bench?</a></li>
<li>{{p06_ref_note}}</li>
</ul>
</details>
<details><summary>Reproduce</summary>
<ul class="tight small">
<li>{{cite}}</li>
<li>Code, problems and raw results: <a href="https://github.com/chimera-defi/dispatchbench">dispatchbench on GitHub</a>, MIT licence.</li>
<li>Numbers come from <code>results/dataset.json</code>, which is built from the <code>results/*.jsonl</code> run files.</li>
</ul>
</details>
</section>
<section class="notes" id="notes">
<h2><span class="num"></span>Code quality and evidence</h2>
<details><summary>Code quality</summary>
{{table:quality}}
<p class="small">Complexity counts branches; lint counts style warnings; time and memory compare reference solutions.</p>
<p class="small">The blind review used one reviewer and one solution per cell.</p>
{{table:blind}}
</details>
{{w_everything}}
<p class="small">Sonnet's code read worst in a blind review.</p>
<details class="small"><summary>Codex fast mode and xhigh</summary>
<p class="small">On the {{set_label}}, fast mode kept every pass and was {{fm_faster}} faster. Median times: {{fm_fast_s}} s vs {{fm_ctrl_s}} s. {{fm_unmatched}} Price: {{fm_mult}} list, not a measured bill. xhigh effort (above high): same passes, {{fm_x_cost}} the cost, slower, no better code.</p>
<p class="small">The blind read covered {{bl_n}} solutions. A code-only reviewer would refuse to merge {{bl_blocks}}, all sonnet-medium. It scored {{bl_sonnet_score}}. Other configs scored {{bl_other_scores}} with none blocked. One reviewer and one solution per cell: a sign of bad code, not a ranking.</p>
<p class="small">{{blind_caption}}</p>
</details>
<details class="small"><summary>Code quality columns and scope</summary>
<h4>Code quality columns</h4>
<ul class="tight small">
<li>Complexity = cyclomatic complexity (branch count) of the most complex function, via radon.</li>
<li>Lint = ruff style warnings per solution.</li>
<li>Worse growth = time-growth exponent more than {{growth_margin}} above the reference's.</li>
<li>Time vs ref = run time divided by the reference solution's.</li>
<li>Mem vs ref = memory divided by the reference solution's.</li>
<li>Below {{ref_unit}} is faster or leaner.</li>
</ul>
<h4>Code quality scope</h4>
<ul class="tight small">
<li>Scored once, on {{q_date}}: main-ladder passing solutions from the configs that existed then, {{q_rows}} rows.</li>
<li>Configs added later, and most fast-mode rows, are not scored.</li>
<li>All {{n_solutions}} solutions are in <code>results/solutions</code>.</li>
<li>On {{q_worst_problem}}, {{q_slow_n}} solutions run slower than the reference. Slower means at least {{q_slow_bar}} longer. The smallest slowdown is {{q_slow_lo}}. They come from {{q_slow_cfgs}} configs. The worst is a {{q_worst_cfg}} solution at {{q_worst_x}}.</li>
</ul>
<h4>Fast-mode control</h4>
<p class="small">The default-tier control is a separate {{fm_n}}-try run. Its {{fm_ctrl_s}} s differs from the Results row.</p>
</details>
<details id="appendix"><summary>Appendix</summary>
<p class="small">Headline numbers: see <a href="#method">How it was run</a>.</p>
<h3>Codex CLI in the main benchmark</h3>
<ul class="tight small">
<li>Codex also answered through its own CLI in the main benchmark.</li>
<li>We ignored personal settings. Codex has no tools-off switch: it ran in a read-only sandbox with a do-not-use-tools instruction.</li>
<li>The <code>luna-*-bare</code> rows test how much Codex's system prompt and tool text matter.</li>
</ul>
<p class="small">Repo-task rows were rerun with a clean Codex home.</p>
<p class="small">A clean rerun checked {{isolation_calls_matched}} other calls.</p>
<p class="small">It passed {{isolation_passes_isolated}} versus {{isolation_passes_original}} originally, so those rows were kept.</p>
<h3>Failures and later runs</h3>
<p class="small">Too slow = exceeding the grader's time limit for that case.</p>
<ul class="tight">
<li><b>L7: haiku-low has misses; sonnet-medium passed every try.</b><ul>
<li>Each problem had {{repeats}} tries.</li>
<li>Problems:<ul>{{l7_problem_items}}</ul></li>
<li>haiku-low passed {{l7_hl_k}}. It cost {{l7_haiku_low_upp}} per pass.</li>
<li>sonnet-medium passed {{l7_sm_k}}. It cost {{l7_sonnet_medium_upp}} per pass.</li>
</ul></li>
<li><b>Escalation: luna-high fixes most of luna-medium's misses.</b><ul>
<li>We reran weak problems at higher effort.</li>
<li>Problems:<ul>{{escalation_problem_items}}</ul></li>
<li>luna-high passed {{esc_k}}.</li>
<li>{{esc_vs}} had passed {{esc_base}}.</li>
</ul></li>
<li><b>Retry vs Haiku: luna-high-bare retries matched Haiku fixes.</b><ul>
<li>Haiku fixed failed sample tests; the pipeline passed {{r_luna_high_bare_haiku_on_fail_k}}.</li>
<li>It cost {{r_luna_high_bare_haiku_on_fail_upp}} per pass.</li>
<li>Same-model retries passed {{r_luna_high_bare_retry_on_fail_k}}.</li>
<li>They cost {{r_luna_high_bare_retry_on_fail_upp}} per pass.</li>
<li>These rows use the {{set_label}}, with {{rescue_n}} attempts each.</li>
</ul></li>
<li><b>Sample tests miss some bad answers.</b><ul>
<li>A fresh luna-high-bare run had {{g_hi_bad}} bad answers.</li>
<li>Checks caught {{g_hi_fixed}}. Haiku fixed {{g_hi_fixed_words}}.</li>
<li>Checks missed {{g_hi_missed}}.</li>
<li>The run without checks had {{r_luna_high_bare_miss}} bad answers.</li>
</ul></li>
<li><b>Planning: Haiku plans cost more than Haiku checks.</b><ul>
<li>luna-low passed {{r_luna_low_k}} without a plan.</li>
<li>It passed {{r_haiku_low_plan_luna_low_k}} with a Haiku plan.</li>
<li>luna-high-bare passed {{r_luna_high_bare_k}} either way.</li>
<li>Both Haiku-plan pipelines cost more than Haiku checking after.</li>
</ul></li>
<li><b>Pilot: every config passed, so the pilot ranked nothing.</b><ul>
<li>The pilot used {{pilot_problems}} well-known LeetCode problems.</li>
</ul></li>
<li><b>Fast-mode pilot: sol61-low got faster; luna-low did not.</b><ul>
<li>The pilot used {{fast_problems}} problems across {{fast_rounds}} rounds.</li>
<li>It used {{fast_mult}} list price.</li>
<li>sol61-low fell from {{fast_sol_def}} s to {{fast_sol_fast}} s.</li>
<li>luna-low {{fast_luna_change}}.</li>
<li>Low-effort fast-mode data: this pilot and terra61-low ⚡ (main ladder and L7; see Terra61 at priority tier).</li>
</ul></li>
<li><b>Original repair run: we lost its prompt but reran committed code.</b><ul>
<li>The original luna-low → Haiku-fixes-all run passed {{r_luna_low_haiku_low_repair_k}}.</li>
<li>The rerun from committed code passed {{r_luna_low_haiku_review_all_k}}.</li>
<li>Both use the {{set_label}}, with {{rescue_n}} attempts per row.</li>
</ul></li>
</ul>
</details>
</section>

<section id="credits">
<h2><span class="num"></span>Credits</h2>
<p class="small">The models that built this bench and wrote this page.</p>
<ul class="tight small">
<li>Claude Opus 5.5, as Wren: plan, runs, analysis and writing, and independent reviews.</li>
<li>Claude Sonnet 5.5: code builds.</li>
<li>Claude Haiku 5.5: scans and claim checks.</li>
<li>Claude Fable 5.2: page and chart rework, and diff reviews.</li>
<li>Codex gpt-6.1-terra: code builds. Codex gpt-6.1-sol: independent reviews.</li>
</ul>
</section>
