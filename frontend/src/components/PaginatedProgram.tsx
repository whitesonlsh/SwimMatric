import React, { useCallback, useLayoutEffect, useMemo, useRef, useState } from 'react';

interface BlockDef {
  id: string;
  node: React.ReactNode;
}

interface ChapterDef {
  key: string;
  tocTitle: string;
  blocks: BlockDef[];
}

interface Props {
  data: any;
  meet: any;
  lanesArr: number[];
  poolTag: string;
  useShortUnit: boolean;
  admission: number;
  sessionGroups: Array<{ label: string; events: any[] }>;
  coverTitleLines: string[];
  coverMetaLines: string[];
}

function chunkArray<T>(arr: T[], size: number): T[][] {
  const out: T[][] = [];
  for (let i = 0; i < arr.length; i += size) {
    out.push(arr.slice(i, i + size));
  }
  return out;
}

/**
 * True fixed-A4 paginated 《秩序册》 renderer for browser printing / Save-as-PDF:
 *   - Page 1 (unnumbered): Cover strictly matching 2025 SCUT geometry
 *   - Page 2 (unnumbered): TOC with dotted leaders & exact measured body page numbers
 *   - Pages 3..N (numbered '- 1 -', '- 2 -', ...): Every chapter cleanly packed into 210mm x 296.5mm A4 pages
 */
export const PaginatedProgram: React.FC<Props> = ({
  data,
  meet,
  lanesArr,
  useShortUnit,
  admission,
  sessionGroups,
  coverTitleLines,
  coverMetaLines,
}) => {
  const measureRef = useRef<HTMLDivElement>(null);
  const rulerRef = useRef<HTMLDivElement>(null);

  const chapters = useMemo<ChapterDef[]>(() => {
    const chs: ChapterDef[] = [];

    // 1. 竞赛规程
    if (meet.regulations_text?.trim()) {
      const blocks: BlockDef[] = [
        {
          id: 'reg-title',
          node: (
            <h2
              className="text-[17pt] font-bold text-center text-black pb-4"
              style={{ fontFamily: '"SimHei", "Microsoft YaHei", sans-serif' }}
            >
              {meet.name}竞赛规程
            </h2>
          ),
        },
      ];
      meet.regulations_text.split('\n').forEach((raw: string, i: number) => {
        const clean = raw.trim().replace(/\*\*/g, '');
        if (!clean || clean === '竞赛规程') return;
        const isH =
          /^(一|二|三|四|五|六|七|八|九|十|十一|十二)、/.test(clean) ||
          ['竞赛项目', '参赛条件', '竞赛办法', '录取名次及计分办法', '报名方式', '其它事项', '其他事项'].includes(clean);
        const noIndent = isH || /^(邮箱：|联系人：|电话：|邮件统一命名：)/.test(clean);
        blocks.push({
          id: `reg-p-${i}`,
          node: (
            <p
              className={`text-[11pt] leading-[1.55] text-black ${isH ? 'font-bold pt-2 pb-0.5' : 'pb-1'} ${
                noIndent ? '' : 'indent-8'
              }`}
              style={{ fontFamily: '"SimSun", serif' }}
            >
              {clean}
            </p>
          ),
        });
      });
      chs.push({ key: 'reg', tocTitle: `${meet.name}竞赛规程`, blocks });
    }

    // 2. 大会组织机构与裁判员名单 (optional)
    if (data.officials?.length > 0) {
      const blocks: BlockDef[] = [
        {
          id: 'off-title',
          node: (
            <h2
              className="text-[16pt] font-bold text-center text-black pb-3"
              style={{ fontFamily: '"SimHei", "Microsoft YaHei", sans-serif' }}
            >
              大会组织机构与裁判员名单
            </h2>
          ),
        },
      ];
      chunkArray<any>(data.officials, 26).forEach((chunk, ci) => {
        blocks.push({
          id: `off-tbl-${ci}`,
          node: (
            <div className="pb-3">
              <table className="bw-table text-[9.5pt]" style={{ fontFamily: '"SimSun", serif' }}>
                <thead>
                  <tr>
                    {['类别', '职务', '姓名', '等级/单位', '备注'].map((h) => (
                      <th key={h} className="py-1.5 px-2 text-center">{h}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {chunk.map((o: any) => (
                    <tr key={o.id}>
                      <td className="py-1 px-2 text-center">{o.category}</td>
                      <td className="py-1 px-2 text-center">{o.role}</td>
                      <td className="py-1 px-2 text-center font-bold">{o.name}</td>
                      <td className="py-1 px-2 text-center">
                        {[o.level, o.organization].filter(Boolean).join(' / ')}
                      </td>
                      <td className="py-1 px-2 text-center">{o.remark}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ),
        });
      });
      chs.push({ key: 'officials', tocTitle: '大会组织机构与裁判员名单', blocks });
    }

    // 3. 参赛队统计
    {
      const unitsFull: any[] = data.units_full || [];
      const blocks: BlockDef[] = [
        {
          id: 'stats-title',
          node: (
            <h2
              className="text-[16pt] font-bold text-center text-black tracking-[0.25em] pb-3"
              style={{ fontFamily: '"SimHei", "Microsoft YaHei", sans-serif' }}
            >
              参 赛 队 统 计
            </h2>
          ),
        },
      ];
      const chunks = chunkArray<any>(unitsFull, 30);
      if (chunks.length === 0) chunks.push([]);
      chunks.forEach((chunk, ci) => {
        const isLast = ci === chunks.length - 1;
        const startIdx = ci * 30;
        blocks.push({
          id: `stats-tbl-${ci}`,
          node: (
            <div className="pb-3">
              <table className="bw-table text-[9.5pt]" style={{ fontFamily: '"SimSun", serif' }}>
                <thead>
                  <tr>
                    {['序号', '参赛单位', '男子人数', '女子人数', '合计'].map((h) => (
                      <th key={h} className="py-1.5 px-2 text-center">{h}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {chunk.map((u: any, idx: number) => (
                    <tr key={u.id}>
                      <td className="py-1 px-2 text-center">{startIdx + idx + 1}</td>
                      <td className="py-1 px-2">
                        {u.name}
                        {u.exhibition_count > 0 ? `（含测试${u.exhibition_count}人）` : ''}
                      </td>
                      <td className="py-1 px-2 text-center">{u.men_count}</td>
                      <td className="py-1 px-2 text-center">{u.women_count}</td>
                      <td className="py-1 px-2 text-center font-bold">{u.total_count}</td>
                    </tr>
                  ))}
                  {isLast && (
                    <tr className="bg-neutral-100 font-bold">
                      <td className="py-1.5 px-2 text-center">总计</td>
                      <td className="py-1.5 px-2">共 {unitsFull.length} 个代表队</td>
                      <td className="py-1.5 px-2 text-center">
                        {unitsFull.reduce((s, u) => s + u.men_count, 0)}人
                      </td>
                      <td className="py-1.5 px-2 text-center">
                        {unitsFull.reduce((s, u) => s + u.women_count, 0)}人
                      </td>
                      <td className="py-1.5 px-2 text-center">
                        {unitsFull.reduce((s, u) => s + u.total_count, 0)}人
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          ),
        });
      });
      chs.push({ key: 'stats', tocTitle: '参赛队统计', blocks });
    }

    // 4. 代表队名单
    {
      const unitsFull: any[] = data.units_full || [];
      const blocks: BlockDef[] = [
        {
          id: 'roster-title',
          node: (
            <h2
              className="text-[16pt] font-bold text-center text-black tracking-[0.25em] pb-3"
              style={{ fontFamily: '"SimHei", "Microsoft YaHei", sans-serif' }}
            >
              代 表 队 名 单
            </h2>
          ),
        },
      ];
      unitsFull.forEach((u: any) => {
        const athChunks = chunkArray<any>(u.athletes || [], 18);
        if (athChunks.length === 0) athChunks.push([]);
        athChunks.forEach((athChunk, ci) => {
          blocks.push({
            id: `roster-u-${u.id}-${ci}`,
            node: (
              <div className="pb-3.5">
                <div
                  className="font-bold text-[10.5pt] text-black pb-0.5"
                  style={{ fontFamily: '"SimHei", "Microsoft YaHei", sans-serif' }}
                >
                  {u.name}（{ci === 0 ? `${u.total_count}人` : '续'}）
                </div>
                {ci === 0 && (u.leader || u.coach || u.staff) && (
                  <div className="text-[9pt] text-neutral-700 pb-1" style={{ fontFamily: '"SimSun", serif' }}>
                    {[
                      u.leader && `领队：${u.leader}`,
                      u.coach && `教练：${u.coach}`,
                      u.staff && `工作人员：${u.staff}`,
                    ]
                      .filter(Boolean)
                      .join('　　')}
                  </div>
                )}
                {ci === 0 && u.relay_events?.length > 0 && (
                  <div className="text-[9pt] text-black pb-1" style={{ fontFamily: '"SimSun", serif' }}>
                    <span className="font-bold">接力报名：</span>
                    {u.relay_events.join('、')}
                  </div>
                )}
                <table className="bw-table text-[9pt]" style={{ fontFamily: '"SimSun", serif' }}>
                  <thead>
                    <tr>
                      <th className="py-1 px-2 w-12 text-center">性别</th>
                      <th className="py-1 px-2 w-24 text-center">姓名</th>
                      <th className="py-1 px-2 text-left">参赛项目</th>
                      <th className="py-1 px-2 w-16 text-center">备注</th>
                    </tr>
                  </thead>
                  <tbody>
                    {athChunk.map((a: any) => (
                      <tr key={a.id}>
                        <td className="py-1 px-1 text-center">{a.gender === '男' ? '男子' : '女子'}</td>
                        <td className="py-1 px-2 text-center font-bold">{a.name}</td>
                        <td className="py-1 px-2">{a.events.join('、')}</td>
                        <td className="py-1 px-1 text-center">{a.is_exhibition ? '测试' : a.remark}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ),
          });
        });
      });
      chs.push({ key: 'roster', tocTitle: '代表队名单', blocks });
    }

    // 5. 竞赛日程
    {
      const blocks: BlockDef[] = [
        {
          id: 'sched-title',
          node: (
            <h2
              className="text-[16pt] font-bold text-center text-black tracking-[0.25em] pb-3"
              style={{ fontFamily: '"SimHei", "Microsoft YaHei", sans-serif' }}
            >
              竞 赛 日 程
            </h2>
          ),
        },
      ];
      sessionGroups.forEach((sg, sgi) => {
        const evChunks = chunkArray<any>(sg.events, 26);
        evChunks.forEach((chunk, ci) => {
          blocks.push({
            id: `sched-sg-${sgi}-${ci}`,
            node: (
              <div className="pb-4">
                {ci === 0 && sg.label && (
                  <div
                    className="font-bold text-[11pt] text-center text-black pb-2"
                    style={{ fontFamily: '"SimHei", "Microsoft YaHei", sans-serif' }}
                  >
                    {sg.label}
                  </div>
                )}
                <table className="bw-table text-[9.5pt]" style={{ fontFamily: '"SimSun", serif' }}>
                  <thead>
                    <tr>
                      {['序号', '性别', '比赛项目', '赛次', '人数/队数', '组数'].map((h) => (
                        <th key={h} className="py-1.5 px-2 text-center">{h}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {chunk.map((ev: any) => {
                      const total = ev.official_count + ev.exhibition_count;
                      const ulbl = ev.is_relay ? '队' : '人';
                      return (
                        <tr key={ev.id}>
                          <td className="py-1.5 px-2 text-center">{ev.event_no}</td>
                          <td className="py-1.5 px-2 text-center">
                            {ev.gender === '男' ? '男子' : ev.gender === '女' ? '女子' : ev.gender}
                          </td>
                          <td className="py-1.5 px-2">{ev.name}</td>
                          <td className="py-1.5 px-2 text-center">{ev.round_type}</td>
                          <td className="py-1.5 px-2 text-center">
                            {total}{ulbl}{ev.exhibition_count > 0 ? `（含测试${ev.exhibition_count}）` : ''}
                          </td>
                          <td className="py-1.5 px-2 text-center">
                            {ev.combined_with_event_id ? '并组' : `共${ev.heats.length}组`}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            ),
          });
        });
      });
      chs.push({ key: 'sched', tocTitle: '竞赛日程', blocks });
    }

    // 6. 项目分组表
    {
      const blocks: BlockDef[] = [
        {
          id: 'heats-title',
          node: (
            <h2
              className="text-[16pt] font-bold text-center text-black tracking-[0.25em] pb-3"
              style={{ fontFamily: '"SimHei", "Microsoft YaHei", sans-serif' }}
            >
              项 目 分 组 表
            </h2>
          ),
        },
      ];
      sessionGroups.forEach((sg, sgi) => {
        if (sg.label) {
          blocks.push({
            id: `heats-sg-${sgi}`,
            node: (
              <div
                className="font-bold text-[11pt] text-center text-black pb-2"
                style={{ fontFamily: '"SimHei", "Microsoft YaHei", sans-serif' }}
              >
                {sg.label}
              </div>
            ),
          });
        }
        sg.events
          .filter((ev: any) => !ev.combined_with_event_id && ev.heats.length > 0)
          .forEach((ev: any) => {
            const total = ev.official_count + ev.exhibition_count;
            const ulbl = ev.is_relay ? '队' : '人';
            const heatChunks = chunkArray<any>(ev.heats, ev.is_relay ? 4 : 7);
            heatChunks.forEach((hChunk, hci) => {
              blocks.push({
                id: `heats-ev-${ev.id}-${hci}`,
                node: (
                  <div className="pb-3.5">
                    <div
                      className="font-bold text-[9.5pt] text-black pb-1"
                      style={{ fontFamily: '"SimHei", "Microsoft YaHei", sans-serif' }}
                    >
                      {ev.event_no}、
                      {ev.heats[0]?.is_combined && ev.heats[0].combined_label
                        ? ev.heats[0].combined_label
                        : `${ev.full_name}  ${ev.round_type}`}
                      {hci > 0 ? '（续）' : ''}
                      <span
                        className="font-normal text-neutral-700 ml-2"
                        style={{ fontFamily: '"SimSun", serif' }}
                      >
                        [{total}{ulbl}/{ev.heats.length}组/取{admission}名]
                      </span>
                    </div>
                    <table className="bw-table text-[8.5pt] table-fixed" style={{ fontFamily: '"SimSun", serif' }}>
                      <thead>
                        <tr>
                          <th className="py-1 w-11 text-center">组/道</th>
                          {lanesArr.map((ln) => (
                            <th key={ln} className="py-1 text-center">第{ln}道</th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {hChunk.map((h: any) => {
                          const lmap = new Map<number, any>(h.lanes.map((x: any) => [x.lane_no, x]));
                          return (
                            <tr key={h.id}>
                              <td className="py-1.5 text-center font-bold bg-neutral-50">{h.heat_no}组</td>
                              {lanesArr.map((ln) => {
                                const o = lmap.get(ln);
                                return (
                                  <td key={ln} className="py-1 px-0.5 text-center align-middle">
                                    {o ? (
                                      <>
                                        <div className="font-bold leading-tight">
                                          {o.name}
                                          {o.is_exhibition ? '(测试)' : ''}
                                        </div>
                                        {!o.is_relay_team && (
                                          <div className="text-[7.5pt] text-neutral-700 leading-tight mt-0.5">
                                            {useShortUnit ? o.unit_short_name : o.unit_name}
                                          </div>
                                        )}
                                        {h.is_combined && o.event_short && (
                                          <div className="text-[7pt] text-neutral-600 leading-tight">
                                            [{o.event_short}]
                                          </div>
                                        )}
                                      </>
                                    ) : null}
                                  </td>
                                );
                              })}
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                ),
              });
            });
          });
      });
      chs.push({ key: 'heats', tocTitle: '项目分组表', blocks });
    }

    return chs;
  }, [data, meet, lanesArr, useShortUnit, admission, sessionGroups]);

  const [paginated, setPaginated] = useState<{
    pages: BlockDef[][];
    chapterPages: Record<string, number>;
  } | null>(null);

  const recomputePages = useCallback(() => {
    const container = measureRef.current;
    const ruler = rulerRef.current;
    if (!container || !ruler) return;

    const maxBodyPx = ruler.getBoundingClientRect().height;
    if (maxBodyPx <= 0) return;

    const pages: BlockDef[][] = [];
    const chapterPages: Record<string, number> = {};

    for (const ch of chapters) {
      chapterPages[ch.key] = pages.length + 1;
      let curPage: BlockDef[] = [];
      let curH = 0;

      for (const blk of ch.blocks) {
        const el = container.querySelector<HTMLElement>(`[data-block-id="${blk.id}"]`);
        const h = el ? el.getBoundingClientRect().height : 0;
        if (curPage.length > 0 && curH + h > maxBodyPx) {
          pages.push(curPage);
          curPage = [blk];
          curH = h;
        } else {
          curPage.push(blk);
          curH += h;
        }
      }
      if (curPage.length > 0) {
        pages.push(curPage);
      }
    }

    setPaginated({ pages, chapterPages });
  }, [chapters]);

  useLayoutEffect(() => {
    recomputePages();
    const fonts = (document as any).fonts;
    if (fonts?.ready) {
      let alive = true;
      fonts.ready.then(() => {
        if (alive) recomputePages();
      });
      return () => {
        alive = false;
      };
    }
  }, [recomputePages]);

  return (
    <>
      {/* Hidden offscreen A4 width measurement sandbox */}
      <div
        aria-hidden="true"
        className="no-print"
        style={{
          position: 'fixed',
          left: '-10000px',
          top: 0,
          width: '176mm',
          visibility: 'hidden',
          pointerEvents: 'none',
        }}
      >
        <div ref={rulerRef} style={{ height: '250mm' }} />
        <div ref={measureRef}>
          {chapters.map((ch) =>
            ch.blocks.map((blk) => (
              <div key={blk.id} data-block-id={blk.id} className="flow-root">
                {blk.node}
              </div>
            ))
          )}
        </div>
      </div>

      {/* Physical Page 1 (unnumbered): Cover strictly matching 2025 SCUT geometry */}
      <div
        className="bg-white text-black mx-auto shadow-md print:shadow-none mb-6 print:mb-0 print-page-break box-border overflow-hidden"
        style={{
          width: '210mm',
          height: '296.5mm',
          padding: '25.4mm 18.2mm',
          fontFamily: '"KaiTi", "STKaiti", "SimSun", serif',
        }}
      >
        <div className="w-full flex flex-col items-center text-center">
          {meet.cover_logo_url ? (
            <img
              src={meet.cover_logo_url}
              alt=""
              style={{ width: '137.8mm', height: 'auto' }}
              className="object-contain"
            />
          ) : (
            <div className="h-[32mm]" />
          )}
          <h1 className="font-normal text-black text-center mt-1" style={{ fontSize: '26pt', lineHeight: 1.4 }}>
            {coverTitleLines.map((line, i) => (
              <React.Fragment key={i}>
                {i > 0 && <br />}
                {line}
              </React.Fragment>
            ))}
          </h1>
          {meet.cover_image_url ? (
            <img
              src={meet.cover_image_url}
              alt=""
              style={{ height: '99.7mm', width: 'auto' }}
              className="object-contain"
            />
          ) : (
            <div className="text-6xl font-bold tracking-[0.5em] text-black py-24">秩 序 册</div>
          )}
        </div>

        <div
          className="text-left text-black"
          style={{
            marginLeft: '35.6mm',
            marginTop: '7mm',
            fontSize: '14pt',
            lineHeight: 1.73,
          }}
        >
          {coverMetaLines.map((line, i) => (
            <div key={i}>{line}</div>
          ))}
        </div>
      </div>

      {/* Physical Page 2 (unnumbered): TOC with exact measured body page numbers */}
      <div
        className="bg-white text-black mx-auto shadow-md print:shadow-none mb-6 print:mb-0 print-page-break box-border overflow-hidden"
        style={{
          width: '210mm',
          height: '296.5mm',
          padding: '26mm 25mm',
        }}
      >
        <h2
          className="text-[18pt] font-bold text-center text-black tracking-[0.4em] mb-10"
          style={{ fontFamily: '"SimHei", "Microsoft YaHei", sans-serif' }}
        >
          目  录
        </h2>
        <div className="space-y-5 text-[13pt] text-black" style={{ fontFamily: '"SimSun", serif' }}>
          {chapters.map((ch) => (
            <div key={ch.key} className="flex items-baseline">
              <span className="shrink-0">{ch.tocTitle}</span>
              <span className="flex-1 border-b border-dotted border-black mx-2 mb-1" />
              <span className="shrink-0 font-normal tabular-nums">
                {paginated?.chapterPages[ch.key] ?? ''}
              </span>
            </div>
          ))}
        </div>
      </div>

      {/* Physical Pages 3..N (Body Pages 1..M with centered '- N -' footer) */}
      {(paginated?.pages || []).map((blocks, pageIdx, allPages) => (
        <div
          key={pageIdx}
          className={`bg-white text-black mx-auto shadow-md print:shadow-none mb-6 print:mb-0 box-border relative overflow-hidden ${
            pageIdx < allPages.length - 1 ? 'print-page-break' : ''
          }`}
          style={{
            width: '210mm',
            height: '296.5mm',
            padding: '18mm 17mm 20mm 17mm',
          }}
        >
          {blocks.map((blk) => (
            <div key={blk.id} className="flow-root">
              {blk.node}
            </div>
          ))}
          <div
            style={{
              position: 'absolute',
              left: 0,
              right: 0,
              bottom: '9mm',
              textAlign: 'center',
              fontSize: '9.5pt',
              fontFamily: '"SimSun", serif',
            }}
          >
            - {pageIdx + 1} -
          </div>
        </div>
      ))}
    </>
  );
};
