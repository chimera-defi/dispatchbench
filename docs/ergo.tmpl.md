<header class="head">
<p class="ds-kicker">Ergo runs · {{ergo_dates}} UTC · USD unless marked CA$</p>
<h1>Amazon Ergo-1.0 on a coding benchmark</h1>
</header>
<section class="verdict">
<p class="small winner-context">For anyone deciding whether to send coding tasks to Amazon Ergo-1.0 on Bedrock instead of Claude or Codex.</p>
<b>{{ergo_route}}</b>
<p>{{ergo_verdict}} {{ergo_verdict_why}}</p>
</section>
<section>
<script type="application/json" id="data">__DATA__</script>
{{w_price_speed_chart}}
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
<details class="small" id="price-sources"><summary>Price sources, dates and subscription arithmetic</summary>
<ul class="tight">
<li>{{ergo_sources}}</li>
</ul>
</details>
</section>
<section>
<p class="small muted">Ergo ran {{n_problems}} main-ladder problems and {{n_l7}} harder L7 problems with tools off. Ergo attempted {{repeats}} tries per problem. Hidden tests checked finished answers. The comparison uses the first {{ergo_repeats}} tries.</p>
<p class="small">Part of <a href="./">DispatchBench: which model should a coding task go to?</a></p>
</section>
