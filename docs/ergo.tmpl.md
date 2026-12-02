<header class="head">
<h1>Amazon Ergo-1.0 on a coding benchmark</h1>
</header>
<section class="verdict">
<p class="small winner-context">For teams weighing Amazon Ergo-1.0 on Bedrock against Claude and Codex for coding tasks.</p>
<b>{{ergo_verdict}}</b>
</section>
<section>
<script type="application/json" id="data">__DATA__</script>
<script type="application/json" id="ergo-chart">{{ergo_chart_json}}</script>
<div class="chart"><h3>Pick two axes</h3>
<p class="sub">Each point is one model on the same set as the table. Ringed points are the two highlighted rows; the diamond is Ergo.</p>
<div class="ergo-ctl"><label>Across <select id="ergo-x"></select></label><label>Up <select id="ergo-y"></select></label></div>
<div id="ergo-plot" role="img" aria-label="Scatter chart of the models in the table below, with selectable axes"></div>
<div class="ergo-key" id="ergo-key"></div></div>
</section>
<section>
{{table:ergo_summary}}
</section>
<section>
<h3>{{bedrock_one_pass_title}}</h3>
<p class="small">{{bedrock_one_pass_note}}</p>
{{table:bedrock_one_pass}}
</section>
<section>
<ul class="tight small">
<li>{{ergo_lead}}</li>
<li>{{ergo_result}}</li>
<li>{{ergo_cost}}</li>
<li>{{ergo_basis}}</li>
<li>{{ergo_highlights}}</li>
<li>{{ergo_caveats}}</li>
</ul>
</section>
<section>
<p class="small muted">How it was run: {{n_problems}} main-ladder problems and {{n_l7}} harder L7 problems, {{repeats}} tries each for Ergo's own runs (the table uses the first three, as stated above), scored against hidden tests with tools off.</p>
<p class="small">Part of <a href="./">DispatchBench: which model should a coding task go to?</a></p>
</section>
