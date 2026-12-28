/* ==========================================================================
   SRE-Platform 手绘交互游乐场 · Modules
   8 个模块：错误预算 / 镜像拉取风暴 / IaC 爆炸半径 / 序列级联可用性 /
   容量预测 / 云承诺与 Spot / 双写迁移 / 平台剧场。
   数字口径取自 calc/01,05,06,13,16,23 与正文。
   ========================================================================== */
(function () {
  "use strict";

  const PG = window.PG;
  const { appState, awardBadge } = PG;
  const {
    $, esc, f1, toneVar, mkRng, hashSeed,
    sketchLine, sketchArrow, sketchRect, sketchCircle, sketchZigzag, sketchSpeechBubble,
    svgText, measureApprox, formatTs, wrapSvg,
    renderStatusCard, renderExplainer,
    setCaption, setPlaybackUI, stopPlayback,
  } = PG;

  /* =========================================================================
     TAB 0: 错误预算与不可变回滚（calc/05 error_budget_comparison）
     ========================================================================= */

  const tabBudget = {
    slo: 99.95, execMin: 25, detectMin: 5, incidents: 6,
    budget() { return 525600 * (1 - this.slo / 100); },
    rollback() { return { mttr: this.detectMin + 2, exec: 2 }; },
    rebuild() { return { mttr: this.detectMin + this.execMin + 45, exec: this.execMin }; },
    render() {
      const W = 780, H = 440;
      let svg = "";
      const budget = this.budget();
      const rb = this.rollback(), rb2 = this.rebuild();
      const scens = [
        { name: `回滚（不可变 artifact, 2 min）`, mttr: rb.mttr, tone: "green" },
        { name: `改代码重跑 CI（25 min）`, mttr: rb2.mttr, tone: "amber" },
        { name: `CI 卡死加重编（25+45 min）`, mttr: rb2.mttr + 45, tone: "red" },
      ];
      const x0 = 96, x1 = W - 40, yB = 320;
      scens.forEach((s, i) => {
        const y = 90 + i * 90;
        const w = Math.min(560, (s.mttr / 120) * 560);
        svg += sketchRect(x0, y, w, 40, { seed: `eb-${i}`, fill: toneVar(s.tone, "fill"), stroke: toneVar(s.tone, "stroke"), width: 2, shadow: i === 0 });
        svg += svgText(x0 + w / 2, y + 25, `${s.mttr} min (${(s.mttr / budget * 100).toFixed(2)}%/incident)`, { size: 11, mono: true, weight: 700, fill: toneVar(s.tone, "text") });
        svg += svgText(x0, y - 10, s.name, { anchor: "start", size: 11, weight: 700, fill: "var(--ink)" });
      });

      const rbBurn = rb.mttr * this.incidents / budget * 100;
      const rb2Burn = (rb2.mttr + 45) * this.incidents / budget * 100;
      svg += sketchRect(70, 350, W - 140, 82, { seed: "eb-card", fill: "var(--green-fill)", stroke: "var(--green-stroke)", width: 2, shadow: true });
      svg += svgText(94, 376, `SLO ${this.slo}% → 年错误预算 ${budget.toFixed(0)} min；6 次 incident：回滚 ${rbBurn.toFixed(1)}%、 CI 重建 ${rb2Burn.toFixed(1)}%`, { anchor: "start", size: 12, mono: true, weight: 700, fill: "var(--ink)" });
      svg += svgText(94, 404, `回滚 2min 是「标准交付」的底线；重编 25min 再吃 45min CI 卡死就是 12× 预算×变 ×你也买不起的 incident`, { anchor: "start", size: 11.5, weight: 700, fill: "var(--green-text)" });

      $("stage-host").innerHTML = wrapSvg(W, H, svg);
      setCaption(
        `错误预算 = 525600×(1−SLO)=${budget.toFixed(0)} min/年。回滚不可变 artifact 2 min vs 改代码 25 min vs CI 卡死 70 min，每次 incident 烧掉的预算差 35× 。这就「immutable 交付 + 一键回滚」的底线。`,
        rb2Burn > budget * 1.2
      );
      setPlaybackUI(0, 0, false);
      $("stage-title").textContent = "错误预算：response 是 budget 还是 budget";
      $("stage-title").textContent = "错误预算：最快恢复不是「修得好」";
      $("stage-subtitle").textContent = "回滚不可变 artifact 是预算底线；重编 + CI 卡死是预算的黑洞";
      $("stage-header-extra").innerHTML = `<span class="stamp-badge" style="color:var(--green-stroke)">${budget.toFixed(0)} min/yr</span>`;

      $("invariant-panel").innerHTML = renderStatusCard(
        "ok", "SLO 预算",
        `${budget.toFixed(0)} min/yr`,
        [
          { label: "SLO", val: `${this.slo}%`, cls: "blue" },
          { label: "回滚 MTTR", val: `${rb.mttr} min`, cls: "green" },
          { label: "重建 MTTR", val: `${rb2.mttr} min`, cls: "amber" },
          { label: "事故预算烧", val: `${rb2Burn.toFixed(1)}%`, cls: rb2Burn > budget * 1.2 ? "red" : "green" },
        ]
      );

      $("controls-panel").innerHTML = `
        <div class="panel-heading"><span>SLO 与事故</span></div>
        <div class="ctrl-group"><div class="ctrl-label"><span>SLO = <strong>${this.slo}%</strong>（99.9 / 99.95 / 99.99）</span></div>
          <input class="ctrl-slider" type="range" min="99.9" max="99.99" step="0.005" value="${this.slo}" data-eb="slo" /></div>
        <div class="ctrl-group"><div class="ctrl-label"><span>重编执行 = <strong>${this.execMin}</strong> min · 事件 ${this.incidents}/yr</span></div>
          <input class="ctrl-slider" type="range" min="10" max="60" step="5" value="${this.execMin}" data-eb="execMin" /></div>
      `;

      $("explainer-panel").innerHTML = renderExplainer(
        "为什么「重跑 CI」是最贵的恢复方法？",
        `<p>错误预算是全年的「服务可用性预算」——SLO 99.95% = 每年 2630 min、99.9% = 5260 min。在这预算是每个 incident按 MTTR 烧的，由 response 策略决定你能承担几个 incident。</p>
         <ul>
           <li><strong>本案</strong>：SLO 99.95%、6次/年、回滚 2min=每次 0.5%预算 共2.9%；改代码重编 25min=每次 5.7%共36%；CI 卡死 70min=每次 16% 共92%。</li>
           <li><strong>关键推断</strong>： 改代码的快乐重编需要一次额外用 25+45min； 不可变回滚只需要 2min—— 即 CD 图像恪优受交付，回滚按钮是预算守印。</li>
           <li><strong>如何用</strong>：夺回滚路径的耐心（蓝绿/金丝雀/直接转变）；改造的 ID 用部署可复用「动摇扫描」。预算味油怎么算在段。 </li>
         </ul>`,
        "../05-cicd-pipeline-resilience/",
        "PLT-05 CI/CD 流水线韧性"
      );

      $("controls-panel").querySelectorAll("[data-eb]").forEach((el) => {
        el.oninput = () => { this[el.dataset.eb] = Number(el.value); this.render(); };
      });
      if (rb2Burn > 50) awardBadge("budget_burn");
    },
    next() {}, prev() {}, seek() {},
    reset() { stopPlayback(); this.slo = 99.95; this.execMin = 25; this.detectMin = 5; this.incidents = 6; this.render(); },
  };

  /* =========================================================================
     TAB 1: 镜像拉取风暴隔离（calc/06 pull storm p2p）
     ========================================================================= */

  const tabPull = {
    nodes: 500, imageGib: 2.0, egressGbps: 10, useP2p: 1,
    tCentral() {
      const totGib = this.nodes * this.imageGib;
      return (totGib * 8 / this.egressGbps / 0.85 + 12) / 60;
    },
    tP2p() {
      const fanout = 2;
      const depth = Math.log(Math.max(1, this.nodes)) / Math.log(fanout + 1);
      return depth * (this.imageGib * 8 / (20 * 0.85)) / 60 + 0.2;
    },
    render() {
      const W = 780, H = 440;
      let svg = "";
      const tc = this.tCentral(), tp = this.tP2p();
      const x0 = 96, x1 = W - 40, yB = 330;
      const wBar = 140;
      const bars = [
        { label: `中心 registry（${this.egressGbps} Gbps）`, v: tc, tone: "red", x: x0 + 60 },
        { label: `P2P 两路分发树`, v: tp, tone: "green", x: x0 + 320 },
      ];
      const maxV = tc * 1.2;
      bars.forEach((b, i) => {
        const h = (b.v / maxV) * 200;
        svg += sketchRect(b.x, yB - h, wBar, h, { seed: `pl-${i}`, fill: toneVar(b.tone, "fill"), stroke: toneVar(b.tone, "stroke"), width: 2, shadow: true });
        svg += svgText(b.x + wBar / 2, yB - h - 8, `${b.v.toFixed(1)} 分`, { size: 11.5, mono: true, weight: 700, fill: toneVar(b.tone, "text") });
        svg += svgText(b.x + wBar / 2, yB + 18, b.label, { size: 9.5, weight: 700, fill: "var(--ink)" });
      });

      const ratio = tc / tp;
      svg += sketchRect(70, 360, W - 140, 72, { seed: "pl-card", fill: "var(--green-fill)", stroke: "var(--green-stroke)", width: 2, shadow: true });
      svg += svgText(94, 386, `${this.nodes} nodes × ${this.imageGib} GiB：中心 registry ${tc.toFixed(1)} 分 vs P2P ${tp.toFixed(1)} 分（压 ×${ratio.toFixed(1)}）`, { anchor: "start", size: 12.5, mono: true, weight: 700, fill: "var(--ink)" });
      svg += svgText(94, 412, `P2P 让医节点同时权限上传——出动风开准 = 节点数 × 上传带宽（不是中心带宽）`, { anchor: "start", size: 11.5, weight: 700, fill: "var(--green-text)" });

      $("stage-host").innerHTML = wrapSvg(W, H, svg);
      setCaption(
        `500 node × 2GiB image 同时拉取：中心 registry 要 ${tc.toFixed(1)} 分（被中心带宽限），P2P 分发树只要 ${tp.toFixed(1)} 分——后者总带宽 = 节点数 × 节点上传，压 ×${ratio.toFixed(1)}。K8s image pull storm 的经典解。拖节点数看。`,
        false
      );
      setPlaybackUI(0, 0, false);
      $("stage-title").textContent = "镜像拉取风暴：中心带宽 = 上限";
      $("stage-subtitle").textContent = "P2P 让节点互相转发——出动带宽是 节点数×上传带宽，不是中心带宽";
      $("stage-header-extra").innerHTML = `<span class="stamp-badge" style="color:var(--green-stroke)">×${ratio.toFixed(1)}</span>`;

      $("invariant-panel").innerHTML = renderStatusCard(
        "ok", "分发结构",
        `压 ×${ratio.toFixed(1)}`,
        [
          { label: "节点", val: `${this.nodes}`, cls: "blue" },
          { label: "镜像", val: `${this.imageGib} GiB`, cls: "blue" },
          { label: "中心 registry", val: `${tc.toFixed(1)} 分`, cls: "red" },
          { label: "P2P 分发树", val: `${tp.toFixed(1)} 分`, cls: "green" },
        ]
      );

      $("controls-panel").innerHTML = `
        <div class="panel-heading"><span>分发规模</span></div>
        <div class="ctrl-group"><div class="ctrl-label"><span>节点 = <strong>${this.nodes}</strong></span></div>
          <input class="ctrl-slider" type="range" min="50" max="2000" step="50" value="${this.nodes}" data-pl="nodes" /></div>
        <div class="ctrl-group"><div class="ctrl-label"><span>镜像 = <strong>${this.imageGib}</strong> GiB · 中心带宽 ${this.egressGbps} Gbps</span></div>
          <input class="ctrl-slider" type="range" min="0.5" max="8" step="0.25" value="${this.imageGib}" data-pl="imageGib" /></div>
      `;

      $("explainer-panel").innerHTML = renderExplainer(
        "为什么 K8s 大版本上线常常 hang 十几分？",
        `<p>中心 OCI registry 的出动带宽 = egress_gbps / 节点数； 500-多 node 同时在调度器驱动下拉测里就是 pull storm。P2P 分发（dragonfly/kraken 或 image-presave+peer）让已是 nodes 当「节点」再去教别人——outbound的总带宽变成节点数×节点上传。</p>
         <ul>
           <li><strong>本案</strong>：500 node × 2GiB image，中心 10Gbps-registry 要 ${tc.toFixed(1)} 分。两路分发树（k=2，上传共享）只用 ${tp.toFixed(1)} 分，压 ×${ratio.toFixed(1)}。</li>
           <li><strong>Kafka</strong>：Helm imagePullPolicy、每日长角-pre-pull 下单镜像、distribution 大 image 保 local cache。</li>
           <li><strong>思恃</strong>：Apple 都 pull 更像的镜像层级的 sziepackaging、pi-base image 的层级设计上</li>
         </ul>`,
        "../06-artifact-registry-image-distribution/",
        "PLT-06 artifact registry 与镜像分发"
      );

      $("controls-panel").querySelectorAll("[data-pl]").forEach((el) => {
        el.oninput = () => { this[el.dataset.pl] = Number(el.value); this.render(); };
      });
      if (ratio > 20) awardBadge("pull_storm");
    },
    next() {}, prev() {}, seek() {},
    reset() { stopPlayback(); this.nodes = 500; this.imageGib = 2.0; this.egressGbps = 10; this.useP2p = 1; this.render(); },
  };

  /* =========================================================================
     TAB 2: IaC 爆炸半径（calc/01 blast_radius_and_outage_frequency）
     ========================================================================= */

  const tabIac = {
    level: 2, chg: 500, pDestructive: 0.002,
    lamRaw() { return this.chg * this.pDestructive; },
    global() {
      const beta = 0.2;
      const catchRates = [0, 0, 0.85, 0.85, 0.85 * 0.85];
      return beta * this.lamRaw() * (this.level === 0 ? 1 : this.level === 1 ? 1 : 1 - catchRates[this.level]);
    },
    render() {
      const W = 780, H = 440;
      let svg = "";
      const lam = this.lamRaw();
      const tiers = [
        { label: "L0 单体无护栏", g: lam, tone: "red" },
        { label: "L1 3 区域并行", g: 0.2 * lam, tone: "amber" },
        { label: "L2 + 1 区域金丝雀 85%", g: 0.2 * lam * 0.15, tone: "blue" },
        { label: "L3 + OPA 门禁 85%", g: 0.2 * lam * 0.15 * 0.15, tone: "purple" },
        { label: "L4 + IAM 删除保护 90%", g: 0.2 * lam * 0.15 * 0.15 * 0.1, tone: "green" },
      ];
      const x0 = 96, x1 = W - 40, yB = 320;
      const bw = (x1 - x0) / tiers.length / 1.6;
      tiers.forEach((t, i) => {
        const x = x0 + i * ((x1 - x0) / tiers.length) + 8;
        const h = (Math.log10(t.g + 0.01) + 2) / (Math.log10(lam + 1) + 2) * 200;
        const active = i === this.level;
        svg += sketchRect(x, yB - h, bw, h, { seed: `ic-${i}`, fill: active ? toneVar(t.tone, "fill") : "var(--paper-card)", stroke: toneVar(t.tone, "stroke"), width: active ? 3 : 2 });
        svg += svgText(x + bw / 2, yB - h - 8, t.g.toFixed(2), { size: 10, mono: true, weight: 700, fill: toneVar(t.tone, "text") });
        svg += svgText(x + bw / 2, yB + 16, t.label, { size: 8.5, weight: 700, fill: active ? "var(--ink)" : "var(--ink-muted)" });
        svg += svgText(x + bw / 2, yB + 32, `${(1 - Math.exp(-t.g)) * 100 < 1 ? "<1" : ((1 - Math.exp(-t.g)) * 100).toFixed(1)}%`, { size: 9, mono: true, fill: toneVar(t.tone, "text") });
        svg += `<g class="svg-clickable" data-ic-m="${i}"><rect x="${x - 4}" y="60" width="${bw + 8}" height="${yB - 60}" fill="transparent"/></g>`;
      });

      const cur = tiers[this.level];
      const pOut = (1 - Math.exp(-cur.g)) * 100;
      svg += sketchRect(70, 356, W - 140, 74, { seed: "ic-card", fill: pOut > 20 ? "var(--red-fill)" : "var(--green-fill)", stroke: "var(--ink)", width: 2, shadow: true });
      svg += svgText(94, 382, `${this.chg} 变 × p=${(this.pDestructive * 100).toFixed(1)}% 破坏 → 裸 λ=${lam.toFixed(2)}/yr；阶级 L${this.level}：全球中断率 λ=${cur.g.toFixed(3)}（${pOut.toFixed(2)}%/yr）`, { anchor: "start", size: 12, mono: true, weight: 700, fill: "var(--ink)" });
      svg += svgText(94, 408, this.level >= 3 ? `✓ 每升一阶在共因β=0.2上加 0.85/0.1 的屏蔽 ——state 分离 + 金丝雀 + OPA + 删除保护是生成爆半径的硬件镜` : "注意：只是『整个代码库放在一个 state + 一个 region』是唯一的 L0——你只能用 du 存储 , 评审跟三步会分之同序况", { anchor: "start", size: 11.5, weight: 700, fill: pOut > 20 ? "var(--red-text)" : "var(--green-text)" });

      $("stage-host").innerHTML = wrapSvg(W, H, svg);
      setCaption(
        `IaC 的事故不是「会不会写错」，是「一次写错全域有谁看到」：L0 是单体无护栏裸 λ/yr、L4 是 state 分 region + 金丝雀 + OPA + 删除保护，全球中断率压 ×${(lam / cur.g).toFixed(0)}。点阶级看到底。`,
        this.level < 2
      );
      setPlaybackUI(0, 0, false);
      $("stage-title").textContent = "IaC 爆炸半径：state 分离的仓锥";
      $("stage-subtitle").textContent = "共因破坏的 IECβ因子要求 state 分离、金丝雀、OPA 、 删除保护 四道屏";
      $("stage-header-extra").innerHTML = `<span class="stamp-badge" style="color:${pOut > 20 ? "var(--red-stroke)" : "var(--green-stroke)"}">λ=${cur.g.toFixed(3)}</span>`;

      $("invariant-panel").innerHTML = renderStatusCard(
        pOut > 20 ? "violated" : "ok",
        "IaC 事故频率",
        `${pOut.toFixed(2)}%/yr`,
        [
          { label: "年变更", val: `${this.chg}`, cls: "blue" },
          { label: "破坏率", val: `${(this.pDestructive * 100).toFixed(1)}%`, cls: "red" },
          { label: "裸 λ", val: `${lam.toFixed(2)}`, cls: "amber" },
          { label: "阶级 L" + this.level + " λ", val: `${cur.g.toFixed(3)}`, cls: "green" },
        ]
      );

      $("controls-panel").innerHTML = `
        <div class="panel-heading"><span>护栏阶级</span></div>
        <div class="ctrl-group"><div class="ctrl-label"><span>年变更 = ${this.chg} · 每次变更共因破坏率 = 0.2% · 共因β=0.2</span></div></div>
        <div class="ctrl-group"><div class="ctrl-label"><span>点柱状切换 L0-L4，看每多一道护栏怎么把中断率压下去</span></div></div>
      `;

      $("explainer-panel").innerHTML = renderExplainer(
        "为什么 Terraform 的代价不是「写错」，而是「共因写错」？",
        `<p>一次基础设施跨 region 的全域中断几乎不是「单点破坏率^3」的独立冲突，而是「state 同库 + 上线同 window」的共因还有β=0.2— IEC 61508 模型说明为什么不能低估全球的共因风险。</p>
         <ul>
           <li><strong>径悟</strong>：L0 全球中断 ${lam.toFixed(2)}/yr；L4 用 state 按 region/环境分离 + 金丝雀 85% 拦截 + OPA 高危删除 85%拦截 + IAM 禁删 90%拦截，压到 ${cur.g.toFixed(4)}/yr——共因压 ×100。</li>
           <li><strong>关键</strong>：state 分离不因为「两地三中心的成本」，而是「共因破坏宿主」的断体器 infrustructure as code.</li>
           <li><strong>治理</strong>： TFLint/OPA/Conftest + plan 自动门禁 + 删除 flag 明确删除保护。</li>
         </ul>`,
        "../01-iac-state-blast-radius/",
        "PLT-01 IaC State 与爆炸半径"
      );

      $("stage-host").querySelectorAll("[data-ic-m]").forEach((g) => {
        g.onclick = () => { this.level = Number(g.dataset.icM); this.render(); };
      });
      if (this.level >= 3) awardBadge("iac_l3");
    },
    next() { this.level = (this.level + 1) % 5; this.render(); },
    prev() { this.level = (this.level - 1 + 5) % 5; this.render(); },
    seek(i) { this.level = i % 5; this.render(); },
    reset() { stopPlayback(); this.level = 2; this.chg = 500; this.pDestructive = 0.002; this.render(); },
  };

  /* =========================================================================
     TAB 3: 序列级联可用性（calc/05 serial_chain_availability）
     ========================================================================= */

  const tabChain = {
    n: 6, avail: 99.9,
    chain() { return Math.pow(this.avail / 100, this.n) * 100; },
    render() {
      const W = 780, H = 440;
      let svg = "";
      const c = this.chain();
      const x0 = 96, x1 = W - 40, yBot = 330, yTop = 80;
      const xOf = (n) => x0 + (n / 12) * (x1 - x0);
      svg += sketchLine(x0, yBot, x1, yBot, { seed: "ch-ax", stroke: "var(--ink)", width: 2, single: true });
      svg += svgText(x1, yBot + 20, "串行环节数 →", { anchor: "end", size: 11, mono: true, fill: "var(--ink-muted)" });
      svg += sketchLine(x0, yBot, x0, yTop, { seed: "ch-ay", stroke: "var(--ink)", width: 2, single: true });
      svg += svgText(x0 - 8, yTop - 4, "总可用性 %", { anchor: "end", size: 11, mono: true, fill: "var(--ink-muted)" });

      // curve
      let prev = null;
      for (let n = 1; n <= 12; n++) {
        const a = Math.pow(this.avail / 100, n) * 100;
        const px = xOf(n), py = yBot - (a / 100) * (yBot - yTop);
        if (prev) svg += sketchLine(prev[0], prev[1], px, py, { seed: `ch-c-${n}`, stroke: "var(--blue-stroke)", width: 2.6, single: true });
        prev = [px, py];
      }
      const curA = c;
      const mx = xOf(this.n), my = yBot - (curA / 100) * (yBot - yTop);
      svg += sketchCircle(mx, my, 9, { seed: "ch-m", fill: "var(--blue-fill)", stroke: "var(--blue-stroke)", width: 2.4 });
      svg += svgText(mx + 12, my, `${this.n} 环节 × ${this.avail}% → ${curA.toFixed(2)}%`, { anchor: "start", size: 11, mono: true, weight: 700, fill: "var(--blue-stroke)" });

      svg += sketchRect(70, 358, W - 140, 74, { seed: "ch-card", fill: curA < 99 ? "var(--red-fill)" : "var(--green-fill)", stroke: "var(--ink)", width: 2, shadow: true });
      svg += svgText(94, 384, `${this.n} 个 ${this.avail}% 环比 = A^${this.n} = ${curA.toFixed(2)}%——每多一环就往下滑`, { anchor: "start", size: 12.5, mono: true, weight: 700, fill: "var(--ink)" });
      svg += svgText(94, 410, curA < 99 ? "6+ 环即掉到 99%以下：把序列拆成并联、超用 SLA 标定法，是最直接的办法" : "串行级联的乘法公式 = 为什么 Cloud/SaaS 依赖超长的「超耗」", { anchor: "start", size: 11.5, weight: 700, fill: curA < 99 ? "var(--red-text)" : "var(--green-text)" });

      $("stage-host").innerHTML = wrapSvg(W, H, svg);
      setCaption(
        `调用链各环节都 ${this.avail}%：${this.n} 序列的总可用性 = ${this.avail}%^${this.n} = ${curA.toFixed(2)}%。序列深度是「可用性万磁王」——你的表面 SLA 是各环节 SLA 的积，不是均值。拖环数看。`,
        curA < 99
      );
      setPlaybackUI(0, 0, false);
      $("stage-title").textContent = "串行可用性：SLA 不是均值是乘积";
      $("stage-subtitle").textContent = "调用链的可用性是各环节 SLA 的乘积——Lambda、KMS、服务网格越堆越差";
      $("stage-header-extra").innerHTML = `<span class="stamp-badge" style="color:${curA < 99 ? "var(--red-stroke)" : "var(--green-stroke)"}">${curA.toFixed(2)}%</span>`;

      $("invariant-panel").innerHTML = renderStatusCard(
        curA < 99 ? "violated" : "ok",
        "级联可用性",
        `${curA.toFixed(2)}%`,
        [
          { label: "单环 SLA", val: `${this.avail}%`, cls: "blue" },
          { label: "环节数", val: `${this.n}`, cls: "purple" },
          { label: "级联总 SLA", val: `${curA.toFixed(2)}%`, cls: curA < 99 ? "red" : "green" },
          { label: "对策", val: "并联、降级、缩短链路", cls: "" },
        ]
      );

      $("controls-panel").innerHTML = `
        <div class="panel-heading"><span>调用链</span></div>
        <div class="ctrl-group"><div class="ctrl-label"><span>环节数 = <strong>${this.n}</strong>（1-12）</span></div>
          <input class="ctrl-slider" type="range" min="1" max="12" step="1" value="${this.n}" data-ch="n" /></div>
        <div class="ctrl-group"><div class="ctrl-label"><span>单环 SLA = <strong>${this.avail}%</strong></span></div>
          <input class="ctrl-slider" type="range" min="99" max="99.99" step="0.01" value="${this.avail}" data-ch="avail" /></div>
      `;

      $("explainer-panel").innerHTML = renderExplainer(
        "为什么你的 SLA 永远达不到供应商的 SLA？",
        `<p>微服务系统里，请求要穿过 IAM/服务网格/K8s/数据库等多个环节。如果有 n 个环节，每环可用性 A，retry 量级总可用性 = A^n。</p>
         <ul>
           <li><strong>本案</strong>：单环 99.9%、n=6： 99.4%；std 99.99%、n=4： 99.96%。表面上你是高配，全局到 SLA 供应商一下。</li>
           <li><strong>对策</strong>：串联多结果联型用法（同一服务的多 zone 并悍带「联性排除」），缩短调用深度只留必要的微环节，服务关键路径上用「降级模型」而不是「多个SLA 乘议」。</li>
           <li><strong>分析</strong>：拿「调用链的 SLA = ∏ 环节」做 SEIR 估 、当马用 SLO 保守取「最坏体」路径。</li>
         </ul>`,
        "../18-dependency-mapping-hidden-couplings/",
        "PLT-18 依赖映射与隐藏耦合"
      );

      $("controls-panel").querySelectorAll("[data-ch]").forEach((el) => {
        el.oninput = () => { this[el.dataset.ch] = Number(el.value); this.render(); };
      });
      if (this.n >= 8) awardBadge("chain_deep");
    },
    next() {}, prev() {}, seek() {},
    reset() { stopPlayback(); this.n = 6; this.avail = 99.9; this.render(); },
  };

  /* =========================================================================
     TAB 4: 容量预测 + 安全库存（calc/13 capacity_formula）
     ========================================================================= */

  const tabCapacity = {
    trend: 15, sigma: 5, seasonAmp: 0.15, peakHeading: 0.7,
    forecast() {
      const base = 100 + this.trend * 0.3;
      const season = base * this.seasonAmp * 2;
      const safety = this.sigma * Math.sqrt(2);
      return { base, season, safety, total: base + season + safety };
    },
    render() {
      const W = 780, H = 440;
      let svg = "";
      const f = this.forecast();
      const x0 = 96, x1 = W - 40, yB = 320;
      svg += sketchLine(x0, yB, x1, yB, { seed: "cp-ax", stroke: "var(--ink)", width: 2, single: true });
      svg += sketchLine(x0, yB, x0, 60, { seed: "cp-ay", stroke: "var(--ink)", width: 2, single: true });

      // stacked bar
      const items = [
        { label: "基础", v: f.base, tone: "blue" },
        { label: "季节性峰值", v: f.season, tone: "purple" },
        { label: "安全库存", v: f.safety, tone: "green" },
      ];
      let acc = 0;
      items.forEach((it, i) => {
        const h = (it.v / (f.total * 1.1)) * 200;
        const y = yB - acc - h;
        svg += sketchRect(x0 + 100, y, 220, h, { seed: `cp-${i}`, fill: toneVar(it.tone, "fill"), stroke: toneVar(it.tone, "stroke"), width: 2 });
        svg += svgText(x0 + 210, y + h / 2 + 5, `${it.label} ${it.v.toFixed(0)}`, { size: 10.5, mono: true, weight: 700, fill: toneVar(it.tone, "text") });
        acc += h;
      });
      svg += svgText(x0 + 210, yB - acc - 14, `总容量 ${f.total.toFixed(0)}`, { size: 12, mono: true, weight: 700, fill: "var(--ink)" });

      svg += sketchRect(70, 358, W - 140, 74, { seed: "cp-card", fill: "var(--blue-fill)", stroke: "var(--blue-stroke)", width: 2, shadow: true });
      svg += svgText(94, 384, `需求 = 基础 ${f.base.toFixed(0)} + 季节性 ${f.season.toFixed(0)} + 安全 ${f.safety.toFixed(1)} = ${f.total.toFixed(0)}（峰值利用率 ${(f.base / f.total * 100).toFixed(0)}%）`, { anchor: "start", size: 12, mono: true, weight: 700, fill: "var(--ink)" });
      svg += svgText(94, 410, `多准备一些永远不用的资源，是为了让「被需要时」不为空——容量工程是每一个设施的正当成本`, { anchor: "start", size: 11, weight: 700, fill: "var(--blue-text)" });

      $("stage-host").innerHTML = wrapSvg(W, H, svg);
      setCaption(
        `容量预测的公式 = 基础趋势 + 季节性峰值 + 安全库存。本档 = ${f.total.toFixed(0)}，上面利用率只 ${(f.base / f.total * 100).toFixed(0)}%——「多准备的众所周知不用的资源，是为了不让它「被需要时空用」的正当成本。拖趋势/季节/安全看。`,
        false
      );
      setPlaybackUI(0, 0, false);
      $("stage-title").textContent = "容量三元素：趋势、季节、安全";
      $("stage-subtitle").textContent = "容量工程不是「多买几台」，而是把「趋势、季节、安全」拆明并分别成本化";
      $("stage-header-extra").innerHTML = `<span class="stamp-badge" style="color:var(--blue-stroke)">${f.total.toFixed(0)}</span>`;

      $("invariant-panel").innerHTML = renderStatusCard(
        "ok", "容量构成",
        `${f.total.toFixed(0)} 总容量`,
        [
          { label: "基础", val: `${f.base.toFixed(0)}`, cls: "blue" },
          { label: "季节", val: `${f.season.toFixed(0)}`, cls: "purple" },
          { label: "安全 σ√2", val: `${f.safety.toFixed(1)}`, cls: "green" },
          { label: "峰值利用率", val: `${(f.base / f.total * 100).toFixed(0)}%`, cls: "amber" },
        ]
      );

      $("controls-panel").innerHTML = `
        <div class="panel-heading"><span>需求构成</span></div>
        <div class="ctrl-group"><div class="ctrl-label"><span>趋势增速 = <strong>${this.trend}%</strong> / yr</span></div>
          <input class="ctrl-slider" type="range" min="0" max="50" step="5" value="${this.trend}" data-cp="trend" /></div>
        <div class="ctrl-group"><div class="ctrl-label"><span>季节波动 = <strong>${(this.seasonAmp * 100).toFixed(0)}%</strong> · σ噪声 ${this.sigma}</span></div>
          <input class="ctrl-slider" type="range" min="0" max="0.4" step="0.05" value="${this.seasonAmp}" data-cp="seasonAmp" /></div>
      `;

      $("explainer-panel").innerHTML = renderExplainer(
        "为什么「利用率只有 70%」不是问题而是总价？",
        `<p>容量是企业付出的「被需要就有」的保险：分「基础趋势（长期增长）、季节性峰值（周期波动）、安全库存（噪声）」三个体构成。多准备一些永远不会用到的资源，是为了让「被需要时有效用」。</p>
         <ul>
           <li><strong>本案</strong>：基础 100 + 趋势15% + 季节 30% + 安全 σ√2 = 185；峰值利用率只 ${(f.base / f.total * 100).toFixed(0)}%—— 不是「浪费」是「保险」。 </li>
           <li><strong>安全库存</strong>：按「峰个需求点≈趋势×季节×分布分位」给出——σ√2 是分钟级样本下比「±σ」更稳定的下界。</li>
           <li><strong>联合</strong>： cloud auto-scaling从 提升到优先级用 「基础稳态 + 季节 może公司贫一次」，optimal newsvendor 与承诺帖声。”</li>
         </ul>`,
        "../13-capacity-modeling-demand-forecast/",
        "PLT-13 容量建模与需求预测"
      );

      $("controls-panel").querySelectorAll("[data-cp]").forEach((el) => {
        el.oninput = () => { this[el.dataset.cp] = Number(el.value); this.render(); };
      });
      awardBadge("capacity_safe");
    },
    next() {}, prev() {}, seek() {},
    reset() { stopPlayback(); this.trend = 15; this.sigma = 5; this.seasonAmp = 0.15; this.peakHeading = 0.7; this.render(); },
  };

  /* =========================================================================
     TAB 5: 云承诺 vs Spot vs On-Demand（calc/16 commitment newsvendor）
     ========================================================================= */

  const tabCloud = {
    steadyVcpu: 4000, burstVcpu: 2000, pOd: 0.048, spotDisc: 0.65, commit: 0.4,
    costSteady() { return this.steadyVcpu * this.pOd * (1 - 0.28) * 24 * 30; },
    costBurst() {
      const spotEff = this.pOd * (1 - this.spotDisc) * 1.03;
      const odPart = this.burstVcpu * (1 - 0.35) * this.pOd;
      return (this.burstVcpu * 0.35 * spotEff + odPart) * 0.25 * 24 * 30;
    },
    render() {
      const W = 780, H = 440;
      let svg = "";
      const cs = this.costSteady() / 1000, cb = this.costBurst() / 1000, totK = cs + cb;
      const save = (this.steadyVcpu + this.burstVcpu) * this.pOd * 24 * 30 / 1000 - totK;

      const lanes = [
        { label: `稳态 ${this.steadyVcpu} vCPU × 1yr = 28%折`, v: cs, tone: "blue", x: 130 },
        { label: `突发 ${this.burstVcpu} vCPU × 35% spot + 65% OD`, v: cb, tone: "purple", x: 380 },
      ];
      const maxV = 100;
      lanes.forEach((l, i) => {
        const h = (l.v / maxV) * 180;
        const bw = 150;
        svg += sketchRect(l.x, 90 + (180 - h), bw, h, { seed: `cl-${i}`, fill: toneVar(l.tone, "fill"), stroke: toneVar(l.tone, "stroke"), width: 2, shadow: true });
        svg += svgText(l.x + bw / 2, 88 + (180 - h), `$${l.v.toFixed(0)}K/月`, { size: 11.5, mono: true, weight: 700, fill: toneVar(l.tone, "text") });
        svg += svgText(l.x + bw / 2, 290, l.label, { size: 9.5, weight: 700, fill: "var(--ink)" });
      });

      svg += sketchRect(70, 320, W - 140, 112, { seed: "cl-card", fill: "var(--green-fill)", stroke: "var(--green-stroke)", width: 2, shadow: true });
      svg += svgText(94, 348, `稳态+突发组合：￥${totK.toFixed(0)}K/月；比全部 On-Demand (${((this.steadyVcpu + this.burstVcpu) * this.pOd * 24 * 30 / 1000).toFixed(0)}K)省 $${save.toFixed(0)}K`, { anchor: "start", size: 12, weight: 700, fill: "var(--ink)" });
      svg += svgText(94, 376, `稳态用 3yr RI/SP 28-40%折、突发用 Spot 60-75%折+65% OD buffer ——「承诺覆盖稳态、Spot 扛突发、OD 兜不稳」`, { anchor: "start", size: 11.5, fill: "var(--ink)" });
      svg += svgText(94, 404, save > 20 ? "✓ 组合阶梯相当于用调度能力换回成本——Spot Drain 中断可被检查点/调度师住" : "↑把 burst 压上 35% 或 commit 排到 RI/SP 水平", { anchor: "start", size: 11.5, weight: 700, fill: "var(--green-text)" });

      $("stage-host").innerHTML = wrapSvg(W, H, svg);
      setCaption(
        `FinOps 的组合价：稳态 ${this.steadyVcpu}v 用 RI/SP 长期承诺换 28%+ 折、突发 ${this.burstVcpu}v 用 35% Spot + 65% On-Demand 扇。云成本不是「用多少付多少」，而是「预测到的用承诺、预测不到的用 Spot 加 OD」。`,
        save > 20
      );
      setPlaybackUI(0, 0, false);
      $("stage-title").textContent = "云承诺、Spot 与 On-Demand 阶梯";
      $("stage-subtitle").textContent = "云成本 = 稳态承诺折扣 + Spot 的 burst 折 + On-Demand 的不稳定扇";
      $("stage-header-extra").innerHTML = `<span class="stamp-badge" style="color:var(--green-stroke)">-$${save.toFixed(0)}K</span>`;

      $("invariant-panel").innerHTML = renderStatusCard(
        "ok", "云成本",
        `$${totK.toFixed(0)}K/月`,
        [
          { label: "稳态", val: `${this.steadyVcpu}v → $${cs.toFixed(0)}K`, cls: "blue" },
          { label: "突发", val: `${this.burstVcpu}v → $${cb.toFixed(0)}K`, cls: "purple" },
          { label: "总计", val: `$${totK.toFixed(0)}K`, cls: "green" },
          { label: "节省", val: `$${save.toFixed(0)}K/月`, cls: "green" },
        ]
      );

      $("controls-panel").innerHTML = `
        <div class="panel-heading"><span>负载分布</span></div>
        <div class="ctrl-group"><div class="ctrl-label"><span>稳态 = <strong>${this.steadyVcpu}</strong> vCPU · 突发 ${this.burstVcpu} v</span></div>
          <input class="ctrl-slider" type="range" min="1000" max="8000" step="500" value="${this.steadyVcpu}" data-cl="steadyVcpu" /></div>
        <div class="ctrl-group"><div class="ctrl-label"><span>Spot 折 = <strong>${(this.spotDisc * 100).toFixed(0)}%</strong>· RI/SP 折 28%</span></div>
          <input class="ctrl-slider" type="range" min="0.3" max="0.8" step="0.05" value="${this.spotDisc}" data-cl="spotDisc" /></div>
      `;

      $("explainer-panel").innerHTML = renderExplainer(
        "为什么「Spot」不是「免费」而是「有效产出被代替中断」？",
        `<p>FinOps 的核心洞察：稳态与 burst 用不同的 variable 换成本——稳态长跑用 RI/SP 换「跑不掉」换 28-40%折，突发 change 用 Spot 把 CPU 给到跑超回 Quarter 后用「被 het预期」换 60-75%折。</p>
         <ul>
           <li><strong>本案</strong>： steady 4000v × 3yr RI + burst 2000v × 35% Spot / 65% OD，比 on-demand 一月save约 $${save.toFixed(0)}K/月。</li>
           <li><strong>newsvendor</strong>：承诺量 c = 模定的服务环（on-demand率+折扣））—— 即令期容 forecast + σ 决定 optimal commit。</li>
           <li><strong>防线</strong>：Spot drain 2 分钟警告接 flush、勾选保存断点 + fallback OD——生态扇才能「被需要时立刻在线」。</li>
         </ul>`,
        "../16-cloud-finops-unit-economics/",
        "PLT-16 云 FinOps 与单位经济"
      );

      $("controls-panel").querySelectorAll("[data-cl]").forEach((el) => {
        el.oninput = () => { this[el.dataset.cl] = Number(el.value); this.render(); };
      });
      if (save > 30) awardBadge("finops_save");
    },
    next() {}, prev() {}, seek() {},
    reset() { stopPlayback(); this.steadyVcpu = 4000; this.burstVcpu = 2000; this.pOd = 0.048; this.spotDisc = 0.65; this.commit = 0.4; this.render(); },
  };

  /* =========================================================================
     TAB 6: 双写迁移的 90/10（calc/23 decommission_wave_blast_model）
     ========================================================================= */

  const tabMig = {
    day: 40, ttlS: 60,
    residual() { return Math.exp(-this.day / 30) * 20; }, // stylized: day/TTL decay
    dualCost() { return Math.min(100, this.day / 90 * 100); },
    render() {
      const W = 780, H = 440;
      let svg = "";
      const x0 = 96, x1 = W - 40, yBot = 330, yTop = 70;
      const xOf = (d) => x0 + (d / 100) * (x1 - x0);
      svg += sketchLine(x0, yBot, x1, yBot, { seed: "mg-ax", stroke: "var(--ink)", width: 2, single: true });
      svg += svgText(x1, yBot + 20, "迁移天数 →", { anchor: "end", size: 11, mono: true, fill: "var(--ink-muted)" });
      svg += sketchLine(x0, yBot, x0, yTop, { seed: "mg-ay", stroke: "var(--ink)", width: 2, single: true });
      svg += svgText(x0 - 8, yTop - 4, "残留流量 %", { anchor: "end", size: 11, mono: true, fill: "var(--ink-muted)" });

      // migration curve: 90/10 shape
      let prev = null;
      for (let d = 0; d <= 100; d += 2) {
        let r;
        if (d < 30) r = 100 - (d / 30) * 70; // first 30 days: rapid to 30%
        else r = 30 * Math.exp(-(d - 30) / 40);
        const px = xOf(d), py = yBot - (r / 100) * (yBot - yTop);
        if (prev) svg += sketchLine(prev[0], prev[1], px, py, { seed: `mg-${d}`, stroke: "var(--red-stroke)", width: 2.6, single: true });
        prev = [px, py];
      }
      const mx = xOf(this.day), mr = this.day < 30 ? 100 - (this.day / 30) * 70 : 30 * Math.exp(-(this.day - 30) / 40);
      const my = yBot - (mr / 100) * (yBot - yTop);
      svg += sketchCircle(mx, my, 9, { seed: "mg-m", fill: "var(--red-fill)", stroke: "var(--red-stroke)", width: 2.4 });
      svg += svgText(mx + 12, my, `day ${this.day}：残留 ${mr.toFixed(1)}%`, { anchor: "start", size: 11, mono: true, weight: 700, fill: "var(--red-stroke)" });

      svg += sketchRect(70, 358, W - 140, 74, { seed: "mg-card", fill: mr > 20 ? "var(--red-fill)" : "var(--green-fill)", stroke: "var(--ink)", width: 2, shadow: true });
      svg += svgText(94, 384, `双写重叠期间：day ${this.day}，残留流量 ${mr.toFixed(1)}%；「90% 流量在 30 天迁完、剩下 10% 还要 70 天才能拨净」`, { anchor: "start", size: 12, weight: 700, fill: "var(--ink)" });
      svg += svgText(94, 410, mr > 20 ? "✗ 还够不上「只拔脱」——出事故是指到常者都因为「尽量 100% 迁移」的不现实" : "✓ 残留率低可把他们摘了", { anchor: "start", size: 11.5, weight: 700, fill: mr > 20 ? "var(--red-text)" : "var(--green-text)" });

      $("stage-host").innerHTML = wrapSvg(W, H, svg);
      setCaption(
        `双写迁移的真实形状是「90% 流量头 30 天迁完，剩下 10% 要 70 天才能拨净」——修改 DNS / 客户端 / SDK 的长尾是双方都付成本的区间。day ${this.day} 的残留 ${mr.toFixed(1)}% 是你还在付费的「双写期成本」。`,
        mr > 20
      );
      setPlaybackUI(0, 0, false);
      $("stage-title").textContent = "双写迁移：90/10 的尾与双写预算";
      $("stage-subtitle").textContent = "前 30 天迁 90%、剩下 10% 是整个迁移的 70%成本—— 迁移要 budget dual-running";
      $("stage-header-extra").innerHTML = `<span class="stamp-badge" style="color:${mr > 20 ? "var(--red-stroke)" : "var(--green-stroke)"}">${mr.toFixed(1)}%</span>`;

      $("invariant-panel").innerHTML = renderStatusCard(
        mr > 20 ? "violated" : "ok",
        "迁移状态",
        `day ${this.day} 残 ${mr.toFixed(1)}%`,
        [
          { label: "天数", val: `${this.day}`, cls: "blue" },
          { label: "残留流量", val: `${mr.toFixed(1)}%`, cls: mr > 20 ? "red" : "green" },
          { label: "90/10", val: "30d→90%、70d→10%", cls: "blue" },
          { label: "DNS TTL", val: `${this.ttlS}s`, cls: "" },
        ]
      );

      $("controls-panel").innerHTML = `
        <div class="panel-heading"><span>迁移进度</span></div>
        <div class="ctrl-group"><div class="ctrl-label"><span>当前天数 = <strong>${this.day}</strong>（0-100）</span></div>
          <input class="ctrl-slider" type="range" min="0" max="100" step="5" value="${this.day}" data-mg="day" /></div>
        <div class="ctrl-group"><div class="ctrl-label"><span>DNS TTL = <strong>${this.ttlS}</strong>s（越低残留衰减越快）</span></div>
          <input class="ctrl-slider" type="range" min="30" max="3600" step="30" value="${this.ttlS}" data-mg="ttlS" /></div>
      `;

      $("explainer-panel").innerHTML = renderExplainer(
        "为什么「迁 90%」比「迁 100%」容易 10×？",
        `<p>双写迁移不会一次转统一：基础设施、 DNS、 客户端长连接、 各领域的 SDK —— 90% 可以用「原路改道」在 30 天迁完，剩下 10% 是「SDK 升级滞伸」「长连接 DNS 冷启动」「过期 client cache」—— 要 70 天才能拨净。</p>
         <ul>
           <li><strong>成本口径</strong>：「90/10」脚本是把 dual-running 的成本预算近似显日—— 前 30 天 dual-running 90% 用、 后 70 天 dual-running 10% 用；低估这个区间会让 infra migration一个「永远也迁不完」的陷阱。</li>
           <li><strong>现篭</strong>：在日常迁移的时候，不用追求 0% 出事故」、「围栏150 天 90-99%就算迁移可以下线旧系统」，剩下下个 sprint 处理。</li>
           <li><strong>评估点</strong>：DNS TTL 衰减、 client cache exipration、 SDK upgrade cycle —— 迁移的「快完」是通过这些不现实定义的。</li>
         </ul>`,
        "../23-large-scale-migration-decommissioning/",
        "PLT-23 大规模迁移与下线"
      );

      $("controls-panel").querySelectorAll("[data-mg]").forEach((el) => {
        el.oninput = () => { this[el.dataset.mg] = Number(el.value); this.render(); };
      });
      if (this.day >= 70) awardBadge("mig_done");
    },
    next() {}, prev() {}, seek() {},
    reset() { stopPlayback(); this.day = 40; this.ttlS = 60; this.render(); },
  };

  /* =========================================================================
     TAB 7: 平台时间剧场
     ========================================================================= */

  const tabTheater = {
    sel: 1,
    items: [
      { icon: "🏦", name: "错误预算", tab: 0, tone: "green", line: "回滚不可变" },
      { icon: "📦", name: "镜像拉取风暴", tab: 1, tone: "amber", line: "P2P 是动出带宽" },
      { icon: "🌋", name: "IaC 爆炸半径", tab: 2, tone: "purple", line: "state 分离" },
      { icon: "🔗", name: "级联 SLA", tab: 3, tone: "blue", line: "SLA 是乘积" },
      { icon: "📈", name: "容量三类", tab: 4, tone: "green", line: "趋势+季节+安全" },
      { icon: "💵", name: "承诺与 Spot", tab: 5, tone: "teal", line: "把折做成组合" },
      { icon: "🌉", name: "双写 90/10", tab: 6, tone: "red", line: "迁移要 budget" },
    ],
    render() {
      const W = 780, H = 460;
      let svg = "";
      const x0 = 80, x1 = W - 60, y = 130;
      svg += sketchLine(x0, y, x1, y, { seed: "pt-ax", stroke: "var(--ink)", width: 2.4, single: true });
      svg += sketchArrow(x1 - 20, y, x1, y, { seed: "pt-ax-a", stroke: "var(--ink)", width: 2, single: true });
      this.items.forEach((it, i) => {
        const x = x0 + (i / (this.items.length - 1)) * (x1 - x0);
        const up = i % 2 === 0;
        const yy = up ? y - 40 : y + 40;
        const active = i === this.sel;
        svg += sketchLine(x, y, x, yy + (up ? 10 : -10), { seed: `pt-t-${i}`, stroke: active ? toneVar(it.tone, "stroke") : "var(--paper-border)", width: active ? 2.6 : 1.6 });
        svg += sketchCircle(x, yy, active ? 17 : 12, { seed: `pt-c-${i}`, fill: active ? toneVar(it.tone, "fill") : "var(--paper-card)", stroke: toneVar(it.tone, "stroke"), width: active ? 2.6 : 2, shadow: active });
        svg += svgText(x, yy + 3, it.icon, { size: active ? 14 : 11 });
        svg += `<g class="svg-clickable" data-pt="${i}"><circle cx="${x}" cy="${yy}" r="22" fill="transparent"/></g>`;
        svg += svgText(x, yy + (up ? -24 : 24), it.name, { size: 10.5, weight: 700, fill: active ? toneVar(it.tone, "text") : "var(--ink-muted)" });
      });
      const m = this.items[this.sel];
      svg += sketchRect(80, 230, W - 160, 140, { seed: "pt-card", fill: toneVar(m.tone, "fill"), stroke: toneVar(m.tone, "stroke"), width: 2.4, shadow: true });
      svg += svgText(W / 2, 268, `${m.icon} ${m.name}`, { size: 20, hand: true, weight: 800, fill: toneVar(m.tone, "text") });
      svg += svgText(W / 2, 300, m.line, { size: 13, fill: "var(--ink)" });
      svg += svgText(W / 2, 332, "点上方里程碑切换，或下方按钮直达对应实验", { size: 11.5, mono: true, fill: toneVar(m.tone, "stroke") });
      svg += `<g><rect x="${W / 2 - 190}" y="${H - 42}" width="380" height="30" rx="8" fill="var(--paper-card)" stroke="${toneVar(m.tone, "stroke")}" stroke-width="2"/>`;
      svg += svgText(W / 2, H - 22, "七个平台课题：从 SLO预算 到迁移", { size: 12, weight: 700, fill: "var(--ink)" });
      svg += `</g>`;

      $("stage-host").innerHTML = wrapSvg(W, H, svg);
      setCaption(`选中「${m.name}」：${m.line}。`, "平台工程的问题不在「能不能自动化」，而在「被默认藏起来的规模、成本与可用性结构」。");
      setPlaybackUI(0, 0, false);
      $("stage-title").textContent = "SRE-Platform 时间剧场：从预算 到迁移";
      $("stage-subtitle").textContent = "错误预算 / 镜像 storm / IaC 半径 / SLA 级联 / 容量 / FinOps / 双写";
      $("stage-header-extra").innerHTML = `<span class="stamp-badge" style="color:${toneVar(m.tone, "stroke")}">${m.name}</span>`;

      $("invariant-panel").innerHTML = renderStatusCard("ok", "平台主线", "7 个实验",
        [
          { label: "当前选中", val: m.name, cls: m.tone },
          { label: "主线", val: m.line, cls: "" },
          { label: "直达实验", val: `Tab ${m.tab + 1}`, cls: "blue" },
        ]
      );

      $("controls-panel").innerHTML = `
        <div class="panel-heading"><span>进入实验</span></div>
        <div class="ctrl-group"><div class="btn-row">
          <button class="action-btn" data-pt-go="${m.tab}" type="button">打开「${esc(m.name)}」实验 →</button>
        </div></div>
        <div class="ctrl-group"><div class="ctrl-label"><span>点上方任一里程碑圆点切换选中</span></div></div>
      `;

      $("explainer-panel").innerHTML = renderExplainer(
        "为什么按「SLO / 推送 / IaC / 云 / 迁移」四路排？",
        `<p>平台工程的艦核心就是把「交付贵、可用性、成本＞迁移尽头」与外部千万台比较的规模结构都量化出来：错误预算与回滚、镜像拉取 storm、IaC 爆炸半径、级联 SLA、容量三元素、云 FinOps、双写迁移。</p>
         <ul>
           <li><strong>SLO</strong>：错误预算定出什么样恢复是「标准綸」</li>
           <li><strong>推送/IaC</strong>：P2P 否热继 pull storm、state 分离隔爆半径；</li>
           <li><strong>云 / 迁移</strong>：级联 SLA、容量三类、FinOps 阶梯、双写 90/10 成本。</li>
         </ul>`,
        "../README/",
        "SRE-Platform 全书地图"
      );

      $("stage-host").querySelectorAll("[data-pt]").forEach((g) => { g.onclick = () => { this.sel = Number(g.dataset.pt); this.render(); }; });
      $("controls-panel").querySelectorAll("[data-pt-go]").forEach((b) => { b.onclick = () => { PG.switchTab(Number(b.dataset.ptGo)); }; });
      awardBadge("platform_map");
    },
    next() { this.sel = (this.sel + 1) % this.items.length; this.render(); },
    prev() { this.sel = (this.sel - 1 + this.items.length) % this.items.length; this.render(); },
    seek(i) { this.sel = i % this.items.length; this.render(); },
    reset() { stopPlayback(); this.sel = 1; this.render(); },
  };

  /* =========================================================================
     TAB 8: 前沿新章实验室（PLT-24 / PLT-23）
     ========================================================================= */

  const FRONTIER_SCENARIOS = [
    {
      id: "plt24-quorum",
      chapter: "PLT-24",
      href: "../24-stateful-workloads-k8s-operators-local-pv/",
      name: "Local NVMe 重建窗口与丢多数派概率",
      xLabel: "单实例数据盘容量 (TB)",
      yLabel: "100 集群年丢多数派 (%)",
      xMin: 1,
      xMax: 16,
      xStep: 1,
      xDefault: 4,
      critX: 8,
      critNote: "8 TB @ 200 MB/s · 14.28%/年",
      riskName: "3 副本 AFR 5%（无治理）",
      safeName: "5 副本 AFR 5%（抗双盘故障）",
      xs: [1, 2, 4, 8, 16],
      riskYs: [1.91, 3.78, 7.42, 14.28, 26.52],
      safeYs: [0.00, 0.00, 0.00, 0.00, 0.01],
      unit: "%",
      blurb: "calc/24.py 实算：Local NVMe 单盘 8 TB 按 200 MB/s 限速重建耗时 11.11 h；3 副本 AFR 5% 下 100 套集群年丢多数派概率达 14.28%（16 TB 升至 26.52%），升至 5 副本或切 CSI 快照可把风险压低三个数量级。",
    },
    {
      id: "plt24-pdb",
      chapter: "PLT-24 · PDB",
      href: "../24-stateful-workloads-k8s-operators-local-pv/",
      name: "节点并行升级批次 K 与 PDB 死锁概率",
      xLabel: "每批并行 Drain 节点数 K",
      yLabel: "撞 PDB 死锁概率 (%)",
      xMin: 1,
      xMax: 9,
      xStep: 1,
      xDefault: 1,
      critX: 2,
      critNote: "K≥2 整轮死锁跃升至 63.6%",
      riskName: "整轮升级总死锁概率",
      safeName: "单批次撞锁概率",
      xs: [1, 2, 3, 6, 9],
      riskYs: [0.00, 63.64, 86.59, 99.28, 99.96],
      safeYs: [0.00, 2.22, 6.48, 28.01, 53.98],
      unit: "%",
      blurb: "calc/24.py Model 3：90 节点混部 30 套 3 副本有状态集群时，随机并行 Drain K=2 台节点，整轮升级触发 PDB + Local PV 三向死锁的概率即达 63.64%（K=3 达 86.59%）；必须拓扑感知分批或串行驱逐。",
    },
    {
      id: "plt23-tail",
      chapter: "PLT-23",
      href: "../23-large-scale-migration-decommissioning/",
      name: "旧系统长尾拖延与迁移回本周期",
      xLabel: "旧平台退服拖延月数 T_tail (月)",
      yLabel: "迁移回本周期 (月)",
      xMin: 0,
      xMax: 12,
      xStep: 1,
      xDefault: 2,
      critX: 6,
      critNote: "拖延 6 月总回本超 3 年",
      riskName: "总回本点（含迁移期）",
      safeName: "纯摊销期（不含迁移期）",
      xs: [0, 2, 4, 6, 9, 12],
      riskYs: [14.5, 22.5, 30.5, 38.5, 50.5, 62.5],
      safeYs: [10.5, 16.5, 22.5, 28.5, 37.5, 46.5],
      unit: " 月",
      blurb: "calc/23.py Model 2：旧平台 $400k/月 迁向 $300k/月，按期关停 14.5 个月回本；最后 10% 长尾若拖延 6 个月，总回本点拉长至 38.5 个月，24 个月净亏损 $1.45M。",
    },
  ];

  function interpSeries(xs, ys, x) {
    if (x <= xs[0]) return ys[0];
    if (x >= xs[xs.length - 1]) return ys[ys.length - 1];
    for (let i = 0; i < xs.length - 1; i++) {
      if (x >= xs[i] && x <= xs[i + 1]) {
        const t = (x - xs[i]) / (xs[i + 1] - xs[i]);
        return ys[i] + t * (ys[i + 1] - ys[i]);
      }
    }
    return ys[ys.length - 1];
  }

  const tabFrontier = {
    scenIdx: 0,
    x: FRONTIER_SCENARIOS[0].xDefault,
    render() {
      const s = FRONTIER_SCENARIOS[this.scenIdx % FRONTIER_SCENARIOS.length];
      if (this.x < s.xMin || this.x > s.xMax) this.x = s.xDefault;
      const W = 780, H = 430;
      const x0 = 74, x1 = W - 46, y0 = 64, y1 = 286;
      const allYs = [...s.riskYs, ...s.safeYs];
      const minY = Math.min(0, ...allYs);
      const maxY = Math.max(...allYs) * 1.12 || 1;
      const px = (xv) => x0 + ((xv - s.xMin) / (s.xMax - s.xMin)) * (x1 - x0);
      const py = (yv) => y1 - ((yv - minY) / (maxY - minY)) * (y1 - y0);

      let svg = "";
      svg += svgText(W / 2, 24, `${s.chapter} · ${s.name}`, { size: 13.5, weight: 800, fill: "var(--ink)" });
      svg += sketchLine(x0, y1, x1, y1, { seed: `fr-ax-${s.id}`, stroke: "var(--ink)", width: 2, single: true });
      svg += sketchLine(x0, y1, x0, y0, { seed: `fr-ay-${s.id}`, stroke: "var(--ink)", width: 2, single: true });
      svg += svgText(x0 - 10, y0 - 6, s.yLabel, { size: 10, mono: true, fill: "var(--ink-muted)", anchor: "end" });
      svg += svgText((x0 + x1) / 2, y1 + 24, s.xLabel, { size: 10.5, mono: true, fill: "var(--ink-muted)" });

      const cx = px(s.critX);
      svg += sketchLine(cx, y1, cx, y0, { seed: `fr-cr-${s.id}`, stroke: "var(--amber-stroke)", width: 1.8, dashed: "6 4", single: true });
      svg += svgText(Math.min(x1 - 54, Math.max(x0 + 54, cx)), y0 + 10, s.critNote, { size: 10, mono: true, weight: 700, fill: "var(--amber-text)" });

      for (let i = 0; i < s.xs.length - 1; i++) {
        svg += sketchLine(px(s.xs[i]), py(s.riskYs[i]), px(s.xs[i + 1]), py(s.riskYs[i + 1]), { seed: `fr-r-${s.id}-${i}`, stroke: "var(--red-stroke)", width: 2.8 });
        svg += sketchLine(px(s.xs[i]), py(s.safeYs[i]), px(s.xs[i + 1]), py(s.safeYs[i + 1]), { seed: `fr-g-${s.id}-${i}`, stroke: "var(--green-stroke)", width: 2.4, dashed: "6 4" });
      }
      const curRisk = interpSeries(s.xs, s.riskYs, this.x);
      const curSafe = interpSeries(s.xs, s.safeYs, this.x);
      const curPx = px(this.x);
      svg += sketchLine(curPx, y1, curPx, y0, { seed: `fr-cur-${s.id}`, stroke: "var(--blue-stroke)", width: 2, dashed: "4 4", single: true });
      svg += sketchCircle(curPx, py(curRisk), 7, { seed: `fr-pr-${s.id}`, fill: "var(--red-fill)", stroke: "var(--red-stroke)", width: 2.4, shadow: true });
      svg += sketchCircle(curPx, py(curSafe), 6, { seed: `fr-pg-${s.id}`, fill: "var(--green-fill)", stroke: "var(--green-stroke)", width: 2.2 });

      svg += sketchLine(x0 + 10, y1 + 48, x0 + 38, y1 + 48, { seed: `fr-lr-${s.id}`, stroke: "var(--red-stroke)", width: 2.8, single: true });
      svg += svgText(x0 + 46, y1 + 52, `${s.riskName}: ${curRisk.toFixed(2)}${s.unit}`, { size: 10.5, mono: true, fill: "var(--red-text)", anchor: "start" });
      svg += sketchLine(W / 2 + 10, y1 + 48, W / 2 + 38, y1 + 48, { seed: `fr-lg-${s.id}`, stroke: "var(--green-stroke)", width: 2.4, dashed: "5 3", single: true });
      svg += svgText(W / 2 + 46, y1 + 52, `${s.safeName}: ${curSafe.toFixed(2)}${s.unit}`, { size: 10.5, mono: true, fill: "var(--green-text)", anchor: "start" });

      const crossed = this.x >= s.critX;
      svg += sketchRect(x0, y1 + 72, x1 - x0, 44, {
        seed: `fr-box-${s.id}`,
        fill: crossed ? "var(--red-fill)" : "var(--green-fill)",
        stroke: crossed ? "var(--red-stroke)" : "var(--green-stroke)",
        width: 1.8, shadow: true, rx: 8,
      });
      svg += svgText((x0 + x1) / 2, y1 + 98, crossed ? `⚠ 参数 ${this.x} 已跨过临界区（${s.critNote}）· 对比红/绿曲线落差` : `✓ 参数 ${this.x} 尚处安全区 · 继续向右拖动可触发临界拐点`, {
        size: 11.5, weight: 800, fill: crossed ? "var(--red-text)" : "var(--green-text)",
      });

      $("stage-host").innerHTML = wrapSvg(W, H, svg);
      setCaption(s.blurb, crossed);
      setPlaybackUI(0, 0, false);
      $("stage-title").textContent = `${s.chapter} · ${s.name}`;
      $("stage-subtitle").textContent = "前沿补篇可拖参数实验室 · 红线无治理 vs 绿线护栏口径（全部源自 calc/ 实算）";
      $("stage-header-extra").innerHTML = `<span class="stamp-badge" style="color:${crossed ? "var(--red-stroke)" : "var(--green-stroke)"}">${s.chapter}</span>`;

      $("invariant-panel").innerHTML = renderStatusCard(
        crossed ? "violated" : "ok",
        crossed ? "已跨临界拐点" : "处于稳态安全区",
        `${s.chapter} · x=${this.x}`,
        [
          { label: s.riskName, val: `${curRisk.toFixed(2)}${s.unit}`, cls: "red" },
          { label: s.safeName, val: `${curSafe.toFixed(2)}${s.unit}`, cls: "green" },
          { label: "临界阈值", val: s.critNote, cls: "blue" },
        ]
      );
      if (crossed) awardBadge("frontier_lab");

      const scenButtons = FRONTIER_SCENARIOS.length > 1
        ? `<div class="ctrl-group"><div class="ctrl-label"><span>切换前沿新章场景</span></div><div class="seg-control">${FRONTIER_SCENARIOS.map((sc, i) => `<button class="seg-btn ${i === this.scenIdx ? "active" : ""}" data-fr-sc="${i}" type="button">${esc(sc.chapter)}</button>`).join("")}</div></div>`
        : "";
      $("controls-panel").innerHTML = `
        <div class="panel-heading"><span>前沿新章参数调节</span></div>
        ${scenButtons}
        <div class="ctrl-group">
          <div class="ctrl-label"><span>${esc(s.xLabel)} = <strong>${this.x}</strong></span></div>
          <input type="range" id="fr-slider" min="${s.xMin}" max="${s.xMax}" step="${s.xStep}" value="${this.x}" style="width:100%" />
        </div>
      `;
      $("controls-panel").querySelectorAll("[data-fr-sc]").forEach((b) => {
        b.onclick = () => {
          this.scenIdx = Number(b.dataset.frSc);
          this.x = FRONTIER_SCENARIOS[this.scenIdx].xDefault;
          this.render();
        };
      });
      const sl = $("fr-slider");
      if (sl) sl.oninput = () => { this.x = Number(sl.value); this.render(); };

      $("explainer-panel").innerHTML = renderExplainer(
        `${s.chapter} 为什么必须用定量曲线卡红线？`,
        `<p>${esc(s.blurb)}</p>`,
        s.href,
        `阅读 ${s.chapter} 完整正文章节`
      );
    },
    next() { stopPlayback(); },
    prev() { stopPlayback(); },
    seek() {},
    reset() {
      const s = FRONTIER_SCENARIOS[this.scenIdx % FRONTIER_SCENARIOS.length];
      this.x = s.xDefault;
      this.render();
    },
  };

  /* -- Badges & boot ----------------------------------------------------------- */

  const BADGES = {
    budget_burn: { icon: "🏦", name: "烧预算", desc: "看重建+CI 卡死比回滚多烧 10×+" },
    pull_storm: { icon: "📦", name: "风暴压缩", desc: "让 P2P 分发压缩 ×20" },
    iac_l3: { icon: "🌋", name: "L3 好手", desc: "台阶 L3 OPA 拦截看爆炸半径压 ×10" },
    chain_deep: { icon: "🔗", name: "链超 8 环", desc: "推到 8+ 环节看级联 SLA 掉到 99%" },
    capacity_safe: { icon: "📈", name: "安全库存", desc: "看到 seasonal+trend+safety 的构成" },
    finops_save: { icon: "💵", name: "FinOps 套利", desc: "让承诺+Spot 节省超 30K/月" },
    mig_done: { icon: "🌉", name: "完美迁移", desc: "拖到 day 70+ 看残留拔净" },
    platform_map: { icon: "🗺", name: "平台地图", desc: "打开平台时间剧场看全书结构" },
    frontier_lab: { icon: "💾", name: "有状态护栏通关", desc: "在 PLT-24/23 实验台看穿 Local PV 丢多数派与 PDB 死锁拐点" },
  };

  const TABS = [tabBudget, tabPull, tabIac, tabChain, tabCapacity, tabCloud, tabMig, tabTheater, tabFrontier];

  const TAB_STATE_FIELDS = {
    0: ["slo", "execMin", "incidents"],
    1: ["nodes", "imageGib", "egressGbps"],
    2: ["level", "chg"],
    3: ["n", "avail"],
    4: ["trend", "seasonAmp"],
    5: ["steadyVcpu", "burstVcpu", "spotDisc"],
    6: ["day", "ttlS"],
    7: ["sel"],
    8: ["scenIdx", "x"],
  };

  PG.boot({
    book: { slug: "sre-platform", title: "SRE-Platform", siteTitle: "SRE-Platform", home: "../" },
    tabs: TABS,
    badges: BADGES,
    stateFields: TAB_STATE_FIELDS,
  });
})();
