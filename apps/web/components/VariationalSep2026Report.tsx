import Image from "next/image";
import { LocalizedLink as Link } from "@/components/LocalizedLink";
import { ReportPrintButton } from "@/components/ReportPrintButton";
import type { MonthlyResearchReport } from "@/lib/monthly-research";
import type { SeoLocale } from "@/lib/seo";

const assetBase = "/research/variational/2026-09";
const datasetUrl = "/downloads/research/variational/2026-09/Variational_Sep2026_Public_Research_Data.zip";

const toc = [
  ["findings", "本期发现"],
  ["tvl", "01 · TVL"],
  ["swap", "02 · Swap 结构"],
  ["event", "03 · 9/24 前后"],
  ["concentration", "04 · 市场集中度"],
  ["treasury", "05 · 金库 / OLP"],
  ["next", "06 · 下一期"],
  ["validation", "数据验证"],
  ["methodology", "方法与数据"],
  ["references", "参考资料"],
] as const;

function ReportToc({ mobile = false }: { mobile?: boolean }) {
  const links = <nav aria-label="报告目录">{toc.map(([id, label]) => <a href={`#${id}`} key={id}>{label}</a>)}</nav>;
  if (mobile) return <details className="monthly-mobile-toc"><summary>报告目录</summary>{links}</details>;
  return <aside className="monthly-report-toc"><strong>REPORT INDEX</strong>{links}</aside>;
}

function ReportFigure({
  src,
  width,
  height,
  alt,
  title,
  source,
  window,
  note,
}: {
  src: string;
  width: number;
  height: number;
  alt: string;
  title: string;
  source: string;
  window: string;
  note: string;
}) {
  return <figure className="monthly-report-figure">
    <Image src={`${assetBase}/${src}`} width={width} height={height} sizes="(max-width: 980px) 100vw, 820px" alt={alt} />
    <figcaption>
      <strong>{title}</strong>
      <div><span><b>Source</b>{source}</span><span><b>Window</b>{window}</span></div>
      <p><b>Note</b>{note}</p>
    </figcaption>
  </figure>;
}

function TableWrap({ children }: { children: React.ReactNode }) {
  return <div className="monthly-report-table-wrap">{children}</div>;
}

export function VariationalSep2026Report({ report, locale }: { report: MonthlyResearchReport; locale: SeoLocale }) {
  return <main className="monthly-report-page">
    <nav className="research-breadcrumb monthly-report-breadcrumb" aria-label={locale === "zh" ? "面包屑" : "Breadcrumb"}>
      <Link href="/">{locale === "zh" ? "首页" : "Home"}</Link><span>/</span>
      <Link href="/research">{locale === "zh" ? "独立研究" : "Research"}</Link><span>/</span>
      <Link href="/research/monthly">{locale === "zh" ? "月度报告" : "Monthly Research"}</Link><span>/</span>
      <span>{report.title}</span>
    </nav>

    <div className="monthly-report-actions" data-print-hidden="true">
      <strong>PerpDEX Research</strong>
      <div><a className="monthly-report-button" href="#methodology">数据与方法</a><a className="monthly-report-button" href="#references">参考资料</a><ReportPrintButton label="打印 / 保存 PDF" /></div>
    </div>

    <article className="monthly-report">
      <header className="monthly-report-hero">
        <span className="monthly-report-eyebrow">MONTHLY RESEARCH · SEPTEMBER 2026</span>
        <h1>{report.title}</h1>
        <p className="monthly-report-dek">9月下旬持仓扩张快于成交增长；已识别 Swap 的成交与持仓出现方向分化。本文把可确认的增长与尚不能确认的用户净入金、真实收入和利润严格分开。</p>
        <div className="monthly-report-meta"><span>PerpDEX 独立数据研究</span><span>发布 · 2026-10-01 UTC</span><span>时间口径 · UTC</span><span className="warning">PARTIAL MONTH COVERAGE</span>{locale === "en" && <span>CHINESE-LANGUAGE REPORT</span>}</div>

        <section className="monthly-coverage" aria-labelledby="coverage-title">
          <div className="monthly-coverage-alert"><strong id="coverage-title">DATA COVERAGE · 先看数据覆盖</strong><p>这不是“所有指标都覆盖 9/1–9/30”的完整月度流水。只有明确标注的公开 TVL 历史序列用于完整月度比较；市场、OI、协议快照与钱包观察主要覆盖 9 月中下旬。</p></div>
          <div className="monthly-coverage-grid">
            <div><span>MONTHLY TVL</span><strong>Aug 31 → Sep 30</strong><p>公开历史聚合序列<br />完整月度比较</p></div>
            <div><span>OFFICIAL API</span><strong>Sep 18 → Sep 30</strong><p>核心 TVL / 累计成交比较<br />官方 API</p></div>
            <div><span>MARKET STRUCTURE</span><strong>Sep 13 → Sep 30</strong><p>核心结构统计多使用 9/18–30<br />市场日快照</p></div>
            <div><span>EVENT / WALLET</span><strong>Sep 17/18 → Sep 30</strong><p>事件窗口 9/17–23 vs 9/24–30<br />钱包余额自 9/18</p></div>
          </div>
          <p className="monthly-coverage-limit">除明确标注的月度 TVL 序列外，本报告中的市场结构、OI、成交及钱包观察并不代表完整的 9 月历史。</p>
        </section>
      </header>

      <section className="monthly-kpi-section" aria-labelledby="at-a-glance">
        <header><div><span>AT A GLANCE</span><h2 id="at-a-glance">9月下旬的结构变化</h2></div><small>核心比较：9/17–23 vs 9/24–30 UTC</small></header>
        <div className="monthly-kpi-grid">
          <div className="good"><strong>+12.8%</strong><span>市场 OI 均值</span><small>后窗口相对前窗口</small></div>
          <div className="good"><strong>+2.9%</strong><span>平均 24h 成交</span><small>同样 7 日、工作日结构一致</small></div>
          <div className="caution"><strong>−8.6%</strong><span>日均周转指标</span><small>成交 / 市场 OI 观察代理</small></div>
          <div><strong>54.8%</strong><span>已识别 Swap 成交份额</span><small>9/18–30 快照加权值</small></div>
          <div><strong>79.5%</strong><span>Top 5 成交份额</span><small>市场结构高度集中</small></div>
          <div><strong>+$1.28M</strong><span>金库 USDC 余额净变化</span><small>余额变化 ≠ 协议收入</small></div>
        </div>
      </section>

      <div className="monthly-report-insight"><strong>核心观察：新增持仓规模比成交增长更明显。</strong><p>Swap 成交均值下降 3.6%，但 Swap OI 均值增加 21.9%；这支持“持仓扩张”的结构观察，但不能据此推断长期用户增长、用户净入金或真实协议利润。</p></div>
      <ReportToc mobile />

      <div className="monthly-report-layout">
        <ReportToc />
        <div className="monthly-report-copy">
          <span className="monthly-section-kicker">KEY FINDINGS</span><h2 id="findings">本期发现</h2>
          <p>9月下旬的数据同时显示了成交活跃与持仓规模扩大。在9月24日前后两个可比的七日窗口里，平均24小时成交增加2.9%，市场OI均值增加12.8%，日均周转指标下降8.6%。新增持仓规模比成交增长更明显。</p>
          <p>按导出表的产品分类，Swap贡献了9月18日至30日成交快照加权值的54.8%，但前后窗口的Swap成交份额下降，Swap OI却上升。这说明交易与持仓结构发生了不同方向的变化。账户留存、用户净入金和真实收入仍需其他证据，本文不以这些结构指标替代它们。</p>
          <TableWrap><table><thead><tr><th>指标</th><th className="numeric">结果</th><th>时间与口径</th></tr></thead><tbody>
            <tr><td>公开历史TVL月度变化</td><td className="numeric">61.1%</td><td>8/31至9/30，同一公开聚合来源</td></tr>
            <tr><td>官方API TVL变化</td><td className="numeric">18.1%</td><td>9/18至9/30，约12日观察区间</td></tr>
            <tr><td>市场OI汇总变化</td><td className="numeric">15.1%</td><td>9/18至9/30，各市场Long+Short之和</td></tr>
            <tr><td>官方累计成交增量</td><td className="numeric">$32.272B</td><td>9/18 23:59至9/30 23:58 UTC</td></tr>
            <tr><td>9/30已识别Swap成交份额</td><td className="numeric">64.5%</td><td>当日约23:02的24小时滚动市场快照</td></tr>
            <tr><td>9/30已识别Swap OI份额</td><td className="numeric">18.9%</td><td>同一市场快照</td></tr>
          </tbody></table></TableWrap>

          <span className="monthly-section-kicker">01 · CAPITAL</span><h2 id="tvl">1. TVL增长有证据，净入金仍待核验</h2>
          <p>公开历史聚合序列的TVL由8月31日的$164.29M增至9月30日的$264.62M，增加$100.34M，增幅61.1%。这是一条来源一致的月度序列，但来源标记为<code>Surf project-defi-metrics / PUBLIC_HISTORY_AGGREGATOR</code>，不是Variational官方历史API。</p>
          <p>官方API在9月18日至30日的可用观察值由$224.26M增至$264.76M，增幅18.1%。两条序列在重叠日期的最大绝对相对差约0.3%。这一接近程度支持数值交叉检查，但不证明聚合来源独立于官方，也不能把官方缺失的前半月历史补写成官方数据。</p>
          <p>官方API文档把TVL定义为Settlement Pools与OLP vault的锁定价值。<sup><a href="#ref-1">[1]</a></sup>因此，本期只能描述平台报告的锁定资本规模增加。TVL变化不能直接等同于用户净存款，或判断变化来自用户、OLP、盈亏结算中的哪一项。</p>
          <ReportFigure src="01_tvl.png" width={1898} height={764} alt="TVL历史与官方观察值" title="TVL历史与官方观察值" source="公开历史聚合序列 + Variational 官方 API" window="月度比较：2026-08-31 → 2026-09-30；官方 API 重叠观察：2026-09-18 → 2026-09-30 UTC" note="公开历史序列上游来源未独立确认；重叠日期最大绝对相对差约 0.3%。" />

          <span className="monthly-section-kicker">02 · PRODUCT MIX</span><h2 id="swap">2. Swap贡献过半成交，工作日与周末差异明显</h2>
          <p>9月18日至30日，导出分类为Swap的市场占每日成交快照加权值的54.8%。9月30日单个快照中，其成交份额为64.5%，OI份额为18.9%。两项份额不同，说明成交活动与存量持仓的分布并不一致，不能仅用成交份额代表平台整体业务结构。</p>
          <p>日序列中，9月19日和26日的已识别Swap滚动成交为0，20日和27日的份额约12%。官方当前文档明确Swap存在关闭时段及周末休市。<sup><a href="#ref-2">[2]</a></sup>图中的变化与这一安排一致，但历史休市时间仍应以当时市场规则核验，不能把这些观察值一概判断为产品衰退或采集故障。</p>
          <p>本期市场表的所有<code>asset_class</code>均为<code>UNKNOWN</code>。125条记录标为Swap，其依据是<code>NAME_PREFIX</code>且分类状态仍是<code>PARTIAL</code>；其余记录全为<code>unknown</code>。本文沿用该分类并保留这一限制，不把未分类部分称为Perp或Crypto，也不宣称已经覆盖全部Swap。</p>
          <ReportFigure src="02_product_mix.png" width={1898} height={1160} alt="每日成交结构及Swap份额" title="每日成交结构及已识别 Swap 份额" source="02_market_daily.csv · PerpDEX calculation" window="核心结构窗口：2026-09-18 → 2026-09-30 UTC" note="Swap 分类来自导出 NAME_PREFIX，分类状态为 PARTIAL；未分类部分不被重命名为 Perp 或 Crypto。" />

          <span className="monthly-section-kicker">03 · STRUCTURE SHIFT</span><h2 id="event">3. 9月24日前后：OI增长快于成交，Swap持仓与成交分化</h2>
          <p>比较9月17日至23日与9月24日至30日的市场日快照。两组均为七日，各包含相同的五个工作日和两个周末日。分界采用9月24日00:00 UTC，作为日历比较锚点；未使用经核验的公告精确发布时间，因此不是严格的公告因果研究。</p>
          <TableWrap><table><thead><tr><th>指标</th><th className="numeric">9/17–9/23</th><th className="numeric">9/24–9/30</th><th className="numeric">变化</th></tr></thead><tbody>
            <tr><td>平均24小时成交</td><td className="numeric">$2.586B</td><td className="numeric">$2.661B</td><td className="numeric">+2.9%</td></tr>
            <tr><td>市场OI均值</td><td className="numeric">$0.900B</td><td className="numeric">$1.016B</td><td className="numeric">+12.8%</td></tr>
            <tr><td>已识别Swap平均24小时成交</td><td className="numeric">$1.466B</td><td className="numeric">$1.413B</td><td className="numeric">-3.6%</td></tr>
            <tr><td>已识别Swap OI均值</td><td className="numeric">$134.22M</td><td className="numeric">$163.55M</td><td className="numeric">+21.9%</td></tr>
            <tr><td>未分类市场平均24小时成交</td><td className="numeric">$1.120B</td><td className="numeric">$1.248B</td><td className="numeric">+11.4%</td></tr>
            <tr><td>日均周转指标</td><td className="numeric">2.88倍/日</td><td className="numeric">2.63倍/日</td><td className="numeric">-8.6%</td></tr>
            <tr><td>已识别Swap成交份额</td><td className="numeric">56.7%</td><td className="numeric">53.1%</td><td className="numeric">-3.58个百分点</td></tr>
            <tr><td>已识别Swap OI份额</td><td className="numeric">14.9%</td><td className="numeric">16.1%</td><td className="numeric">+1.19个百分点</td></tr>
          </tbody></table></TableWrap>
          <p>更值得继续跟踪的是：Swap成交均值下降3.6%，OI均值却增加21.9%。未分类市场成交增加11.4%，贡献了本次观察到的成交均值净增加。这个算术拆分不能进一步归因到某类用户或策略。</p>
          <p>只比较工作日，成交均值增加4.1%，市场OI均值增加12.7%，日均周转指标下降7.4%，方向一致。</p>
          <p>分类市场集合也有变化：TWIS从9月24日首次出现在本次市场表，COPPP从9月29日首次出现。这只是导出内的首次观察日期，不等于正式上线日期。固定使用前一窗口已有的六个Swap ticker，后一窗口成交均值变化-7.0%，OI均值变化+19.0%，仍保留成交下降、持仓增加的方向。</p>
          <p>这些数据支持观察到的持仓扩张，并不能证明增量来自长期投资者，也不能证明积分交易消失。市场价格变化、新市场加入及其他同期因素都可能影响美元计价OI。</p>
          <ReportFigure src="04_event_comparison.png" width={1899} height={764} alt="前后窗口指数比较" title="9月24日前后两个七日窗口指数比较" source="02_market_daily.csv · PerpDEX calculation" window="Pre：2026-09-17 → 09-23；Post：2026-09-24 → 09-30 UTC" note="两组均为 7 日且工作日/周末结构相同；9月24日仅为日历比较锚点，不构成公告因果识别。" />

          <span className="monthly-section-kicker">04 · CONCENTRATION</span><h2 id="concentration">4. 557个观察市场，成交仍高度集中</h2>
          <p>在9月18日至30日的每日快照加权值里，US100S占34.8%。按整个窗口的成交快照累计值排序，固定前五个市场占79.5%，固定前十个占88.5%。9月30日市场表有557个ticker，但市场数量不能代表成交来源的分散程度。</p>
          <TableWrap><table><thead><tr><th>市场</th><th>导出产品分类</th><th className="numeric">成交观察加权份额</th><th className="numeric">观察日平均24h成交</th><th className="numeric">观察天数</th></tr></thead><tbody>
            <tr><td>US100S</td><td>Swap（导出分类）</td><td className="numeric">34.8%</td><td className="numeric">$0.938B</td><td className="numeric">13</td></tr>
            <tr><td>BTC</td><td>未分类</td><td className="numeric">19.6%</td><td className="numeric">$0.529B</td><td className="numeric">13</td></tr>
            <tr><td>ETH</td><td>未分类</td><td className="numeric">9.8%</td><td className="numeric">$0.264B</td><td className="numeric">13</td></tr>
            <tr><td>US500S</td><td>Swap（导出分类）</td><td className="numeric">9.2%</td><td className="numeric">$0.249B</td><td className="numeric">13</td></tr>
            <tr><td>XAUS</td><td>Swap（导出分类）</td><td className="numeric">6.0%</td><td className="numeric">$0.161B</td><td className="numeric">13</td></tr>
            <tr><td>SOL</td><td>未分类</td><td className="numeric">2.4%</td><td className="numeric">$0.065B</td><td className="numeric">13</td></tr>
            <tr><td>HYPE</td><td>未分类</td><td className="numeric">2.2%</td><td className="numeric">$0.059B</td><td className="numeric">13</td></tr>
            <tr><td>XAGS</td><td>Swap（导出分类）</td><td className="numeric">1.8%</td><td className="numeric">$0.048B</td><td className="numeric">13</td></tr>
            <tr><td>ZEC</td><td>未分类</td><td className="numeric">1.4%</td><td className="numeric">$0.036B</td><td className="numeric">13</td></tr>
            <tr><td>XAU</td><td>未分类</td><td className="numeric">1.3%</td><td className="numeric">$0.034B</td><td className="numeric">13</td></tr>
          </tbody></table></TableWrap>
          <p>少数市场承担主要成交，意味着这些市场的交易时段、报价能力与成交变化会显著影响总盘。这个集中度属于市场结构，不是用户或大户集中度，也不能用于推算OLP净敞口。TWIS、COPPP的“日均”仅按其实际观察日计算；其他主要市场覆盖13日。</p>
          <ReportFigure src="03_concentration.png" width={1900} height={762} alt="头部市场成交份额" title="头部市场成交观察加权份额" source="02_market_daily.csv · PerpDEX calculation" window="2026-09-18 → 2026-09-30 UTC" note="成交份额使用每日 24h 快照值之和作为结构权重，不称为精确期间成交。" />

          <span className="monthly-section-kicker">05 · TREASURY</span><h2 id="treasury">5. 金库余额持续增加，但收入与利润仍未闭合</h2>
          <p>9月18日至30日，金库USDC余额由$8.31M增至$9.59M，净变化$1.28M。同期Core OLP钱包观察余额最低$7.72M，最高$22.20M。</p>
          <p>官方OLP文档说明协议收入来自价差分成，当前文档列示20%并注明仍可调整。<sup><a href="#ref-3">[3]</a></sup>但导出没有完整金库逐笔交易，也没有期内资金来源分类。因此，余额净变化不能直接称为9月收入，不能用其除以成交计算收入转化效率，也不能年化成VAR回购能力。</p>
          <p>Core OLP钱包余额只是一个被监控的钱包存量，并不涵盖完整对冲资本、全部Pool中的OLP抵押品或完整损益。余额波动不能直接解释为OLP盈利或亏损。财务章节应待完整金库流水或已核对的官方财务周期数据补齐后扩展。</p>
          <ReportFigure src="05_wallet_balances.png" width={1898} height={772} alt="金库与Core OLP钱包余额" title="金库与 Core OLP 钱包余额" source="07_olp_daily.csv + tracked treasury balance observations" window="2026-09-18 → 2026-09-30 UTC" note="钱包余额是存量观察，不直接等于协议收入、利润或完整 OLP 资本。" />

          <span className="monthly-section-kicker">06 · NEXT CHECKS</span><h2 id="next">6. 下一期需要验证什么</h2>
          <p>优先验证9月下旬新增持仓能否在10月保持，以及Swap持仓增长是否伴随稳定的大额报价。补全带来源证据的市场分类后，再判断增长来自哪类资产。</p>
          <p>账户研究需要真正的历史权益或抵押品数据。当前Pool合约USDC余额不能直接代替用户权益，不能据此给出百万美元用户数、大户留存或新资本贡献。资金事件需识别内部转账、结算与两跳路径，并补全回款覆盖。9月24日才开始的Pool回款索引会造成观测断点，当前不能用于完整的前后净入金比较。</p>
          <p>报价历史与费率原始文件尚未纳入本版计算。拿到后可以继续检验$100K/$1M报价可用率、价差与对应成交覆盖率，以及方向明确的Swap资金费负担。报价需按原始更新时间去重或评估缓存，不能把重复采样当作更多独立报价。</p>

          <section className="monthly-validation" id="validation" aria-labelledby="validation-title">
            <header><h3 id="validation-title">DATA VALIDATION</h3><span>PASS</span></header>
            <div>
              <article><b>✓</b><p><strong>Input integrity</strong><small>生产 CSV SHA-256 与导出校验一致</small></p></article>
              <article><b>✓</b><p><strong>Market/date keys</strong><small>市场-日期键唯一性检查通过</small></p></article>
              <article><b>✓</b><p><strong>OI reconciliation</strong><small>最大绝对误差 4.47e-08</small></p></article>
              <article><b>✓</b><p><strong>Volume reconciliation</strong><small>组件加总最大误差 0.0</small></p></article>
              <article><b>✓</b><p><strong>Window design</strong><small>前后各 7 日，工作日结构一致</small></p></article>
              <article><b>✓</b><p><strong>Source difference</strong><small>重叠日期 TVL 最大绝对相对差约 0.3%</small></p></article>
            </div>
            <p>PASS 代表本版计算与输入一致性检查通过，不代表历史数据完整，也不替代经济语义核验。</p>
          </section>

          <span className="monthly-section-kicker">METHODOLOGY</span><h2 id="methodology">方法与数据说明</h2>
          <TableWrap><table><thead><tr><th>数据</th><th>本版用途</th><th>关键限制</th></tr></thead><tbody>
            <tr><td>01_protocol_daily.csv</td><td>官方TVL、累计成交区间增量、总量交叉检查</td><td>9/14–17约UTC00:00，9/18后接近UTC日末；OI来源发生切换，不连成统一增长曲线</td></tr>
            <tr><td>02_market_daily.csv</td><td>产品结构、集中度、前后窗口、市场OI</td><td>9/13起，每日最新观察通常约23:02 UTC；9/18存在一条较早旧观察；分类不完整</td></tr>
            <tr><td>07_olp_daily.csv</td><td>指定钱包USDC余额</td><td>9/18起，余额不是收入、利润或全体OLP资本</td></tr>
            <tr><td>08_protocol_hourly_sep17_oct01.csv</td><td>采样覆盖核验</td><td>总量从9/18 17:00 UTC才有效；Perp成交全为空；9/25后Swap通常每日仅1个有效小时；不用于完整小时产品对比</td></tr>
            <tr><td>variational_tvl_daily_public.csv</td><td>同来源月度TVL变化</td><td>37个日点，来源是公开历史聚合服务；没有原始上游来源链接，独立性无法确认</td></tr>
          </tbody></table></TableWrap>
          <p>市场OI定义为逐市场<code>oi_long_usd + oi_short_usd</code>的总和。它是本报告内部一致的市场汇总口径，不等于已证实的唯一用户单边OI。官方headline与该汇总的比值在重叠窗口约为1.984至2.018，接近2；不同时间的采样不能直接证明镜像机制，也不能机械地用官方值除2替代市场原值。</p>
          <p>日均周转指标定义为每个观察日的“市场24h成交汇总 ÷ 当时市场OI汇总”，再取日均。它不是成交除以真实日均OI。成交份额及市场集中度使用观察窗口内每日24h成交值之和作为权重；这些求和值只用于结构统计，不称为精确期间成交。累计成交增量单独使用官方同字段相减，精确观察边界为<code>2026-09-18 23:59:00+00:00</code>至<code>2026-09-30 23:58:00+00:00</code>。</p>
          <p>市场与平台快照时间通常相差约一小时，在9/18–30两者24h成交的最大相对差约5.5%。产品份额始终使用市场汇总作分母，不把不同时间的官方总量混入。10月1日记录属于未完成日，已排除本期窗口比较和9月底端点。OI美元变化同时受价格影响，不能直接等同于新增合约数量。</p>
          <p className="monthly-validation-note">上传的四个生产CSV已与交付校验报告的SHA-256一致。完成市场日期键去重检查、Long+Short对账、产品成交加总、前后星期结构及来源差异检查。全部通过的计算校验见<code>ANALYSIS_VALIDATION.json</code>。通过校验不代表历史完整，也不替代经济语义核验。</p>

          <section className="monthly-source-matrix" aria-label="数据来源分层">
            <article><span>PRIMARY SOURCE</span><strong>Variational Official API</strong><p>24h volume, cumulative volume, TVL, market OI and quote-field definitions.</p><b>OFFICIAL</b></article>
            <article><span>OFFICIAL DOCS</span><strong>Swaps / OLP / Settlement Pools</strong><p>Trading windows, product mechanics, OLP spread-share mechanics and collateral structure.</p><b>OFFICIAL</b></article>
            <article><span>HISTORICAL SERIES</span><strong>PUBLIC_HISTORY_AGGREGATOR</strong><p>Used only for the Aug 31 → Sep 30 monthly TVL comparison; upstream provenance is not independently verified.</p><b className="partial">PUBLIC · PROVENANCE PARTIAL</b></article>
            <article><span>PERPDEX DATASET</span><strong>Market / Protocol / Wallet snapshots</strong><p>Observed CSV snapshots, derived structural tables and validation outputs preserved with UTC timestamps.</p><b>REPRODUCIBLE INPUTS</b></article>
          </section>

          <section className="monthly-download-box">
            <div><strong>Research Dataset · September 2026</strong><p>CSV · Derived Tables · Validation · Provenance</p></div>
            <a href={datasetUrl} download>下载研究数据</a>
          </section>

          <span className="monthly-section-kicker">SOURCES</span><h2 id="references">参考资料</h2>
          <p>原始数据来自上述CSV及<code>DELIVERY_INDEX.md</code>、<code>EXPORT_MANIFEST.md</code>、<code>schema_mapping.md</code>、<code>LOCAL_VALIDATION_REPORT.json</code>。本文未使用第三方新闻数据填补历史缺口。</p>
          <ul className="monthly-references">
            <li id="ref-1"><a href="https://docs.variational.io/technical-documentation/api" target="_blank" rel="noopener noreferrer">Variational官方API字段说明</a>：24h成交、累计成交、TVL、市场OI和报价字段；检索日期2026年10月1日（UTC）。</li>
            <li id="ref-2"><a href="https://docs.variational.io/omni/trading/swaps" target="_blank" rel="noopener noreferrer">Variational官方Swaps说明</a>：当前交易时段与产品说明；当前文档不能自动代表整个历史月份。</li>
            <li id="ref-3"><a href="https://docs.variational.io/omni/the-omni-liquidity-provider-olp" target="_blank" rel="noopener noreferrer">Variational官方OLP说明</a>：资本与对冲结构、价差分成及金库机制。</li>
            <li id="ref-4"><a href="https://docs.variational.io/variational-protocol/key-concepts/settlement-pools" target="_blank" rel="noopener noreferrer">Variational官方Settlement Pools说明</a>：Pool抵押品及对手方结构。</li>
          </ul>
        </div>
      </div>
      <footer className="monthly-report-footer"><span>PerpDEX Independent Research · Variational September 2026</span><span>Report window and limitations are preserved in UTC.</span></footer>
    </article>
  </main>;
}
