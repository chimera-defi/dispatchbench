<header class="head">
<p class="ds-kicker">Benchmark</p>
<h1>Amazon Ergo-1.0 on a coding benchmark</h1>
</header>
<section class="verdict">
<p class="small winner-context">Amazon Ergo-1.0 on Bedrock, next to Claude and Codex, on coding tasks.</p>
<b>{{ergo_verdict}}</b>
<p>{{ergo_verdict_why}}</p>
</section>
<section>
<script type="application/json" id="data">__DATA__</script>
<script type="application/json" id="ergo-chart">{{ergo_chart_json}}</script>
<div class="chart"><h3>Pick two axes</h3>
<p class="sub">{{ergo_chart_note}}</p>
<div class="ergo-ctl"><label>Across <select id="ergo-x"></select></label><label>Up <select id="ergo-y"></select></label></div>
<div id="ergo-plot" role="img" aria-label="Scatter chart of the priced models in the table below, with selectable axes and a dashed efficient line"></div>
<div class="ergo-key" id="ergo-key"></div></div>
</section>
<section>
<h2>Results</h2>
<p class="small muted">A call cut at the output cap is not a miss. It is not measured, and it stays out of the line above.</p>
{{table:ergo_summary}}
</section>
<section>
<h2>Dollars per task, by basis</h2>
<p class="small muted">Two bases: API list-price equivalent and subscription. Subscription figures are assumed; sources and arithmetic are in the notes below.</p>
{{table:ergo_dollars}}
<p class="small muted">Dollars include any cut calls (capped rows are marked).</p>
</section>
<section>
<h2>Fit and failure mode</h2>
{{table:ergo_fit}}
</section>
<section>
<h2>How Ergo was run</h2>
<ul class="tight small">
<li>{{ergo_lead}}</li>
<li>{{ergo_result}}</li>
<li>{{ergo_cost}}</li>
</ul>
<details class="small"><summary>Same-footing notes</summary>
<ul class="tight">
<li>{{ergo_basis}}</li>
<li>{{ergo_harness}}</li>
<li>{{ergo_wall}}</li>
</ul>
</details>
<details class="small"><summary>Price sources, dates and subscription arithmetic</summary>
<ul class="tight">
<li>{{ergo_sources}}</li>
</ul>
</details>
</section>
<section>
<p class="small muted">How it was run: {{n_problems}} main-ladder problems and {{n_l7}} harder L7 problems, {{repeats}} tries each for Ergo's own runs, scored against hidden tests with tools off.</p>
<p class="small">Part of <a href="./">DispatchBench: which model should a coding task go to?</a></p>
</section>
