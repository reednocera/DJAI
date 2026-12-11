const escape = value => String(value ?? '').replace(/[&<>"']/g, character => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
})[character]);

const NODE_WIDTH = 166;
const NODE_HEIGHT = 58;
const COLUMN_WIDTH = 246;
const ROW_HEIGHT = 102;
const PADDING = 42;

function layOut(nodes, edges, occurrences) {
  const adjacency = new Map(nodes.map(node => [node.id, []]));
  const hasParent = new Set();
  for (const edge of edges) {
    adjacency.get(edge.source_id)?.push(edge.target_id);
    hasParent.add(edge.target_id);
  }
  const levels = new Map();
  if (occurrences) {
    for (const node of nodes) if (node.position != null) levels.set(node.id, node.position);
    for (const node of nodes) {
      if (node.position == null) continue;
      const queue = [node.id];
      for (const id of queue) {
        for (const target of adjacency.get(id) ?? []) {
          if (levels.has(target)) continue;
          levels.set(target, levels.get(id) + 1);
          queue.push(target);
        }
      }
    }
  }
  const seeds = [
    ...nodes.filter(node => !hasParent.has(node.id) && adjacency.get(node.id).length),
    ...nodes.filter(node => hasParent.has(node.id) || adjacency.get(node.id).length),
    ...nodes,
  ];
  for (const node of seeds) {
    if (levels.has(node.id)) continue;
    const queue = [node.id];
    levels.set(node.id, 0);
    for (const id of queue) {
      for (const target of adjacency.get(id) ?? []) {
        if (levels.has(target)) continue;
        levels.set(target, levels.get(id) + 1);
        queue.push(target);
      }
    }
  }
  const rowByLevel = new Map();
  const positions = new Map();
  const ordered = occurrences ? [...nodes.filter(node => node.position != null), ...seeds] : seeds;
  for (const node of ordered) {
    if (positions.has(node.id)) continue;
    const level = levels.get(node.id);
    const row = rowByLevel.get(level) ?? (occurrences && node.position == null ? 1 : 0);
    rowByLevel.set(level, row + 1);
    positions.set(node.id, [PADDING + level * COLUMN_WIDTH, PADDING + row * ROW_HEIGHT]);
  }
  return positions;
}

function connect(source, target) {
  const [sourceX, sourceY] = source;
  const [targetX, targetY] = target;
  const sy = sourceY + NODE_HEIGHT / 2;
  const ty = targetY + NODE_HEIGHT / 2;
  if (targetX > sourceX) {
    const sx = sourceX + NODE_WIDTH;
    const tx = targetX - 6;
    const middle = (sx + tx) / 2;
    return `M${sx} ${sy}C${middle} ${sy},${middle} ${ty},${tx} ${ty}`;
  }
  if (targetX < sourceX) {
    const sx = sourceX;
    const tx = targetX + NODE_WIDTH + 6;
    const middle = (sx + tx) / 2;
    return `M${sx} ${sy}C${middle} ${sy},${middle} ${ty},${tx} ${ty}`;
  }
  const corner = sourceX + NODE_WIDTH + 38;
  const sx = sourceX + NODE_WIDTH;
  return `M${sx} ${sy}C${corner} ${sy},${corner} ${ty},${sx + 6} ${ty}`;
}

export function renderGraph(nodes, edges, focus, { occurrences = false } = {}) {
  const positions = layOut(nodes, edges, occurrences);
  const titles = new Map(nodes.map(node => [node.id, node.title]));
  const width = Math.max(430, ...[...positions.values()].map(([x]) => x + NODE_WIDTH + PADDING));
  const height = Math.max(244, ...[...positions.values()].map(([, y]) => y + NODE_HEIGHT + PADDING));
  const marker = occurrences ? 'occurrence-arrowhead' : 'arrowhead';
  const action = occurrences ? 'occurrence' : 'graph';
  return `<svg class="set-graph" width="${width}" height="${height}" aria-label="${occurrences ? 'Active set graph' : 'Directed graph of approved transitions'}">
    <defs>
      <marker id="${marker}" markerWidth="6" markerHeight="6" refX="5" refY="3" orient="auto" markerUnits="userSpaceOnUse">
        <path d="M0 0L6 3L0 6Z" fill="#f2b96b"/>
      </marker>
    </defs>
    ${edges.map(edge => {
      const source = positions.get(edge.source_id);
      const target = positions.get(edge.target_id);
      if (!source || !target) return '';
      const path = connect(source, target);
      const summary = edge.label ? ` · ${edge.label}` : '';
      const label = `${titles.get(edge.source_id)} to ${titles.get(edge.target_id)}${summary}`;
      const selected = focus?.type === 'edge' && focus.id === edge.id;
      const labelX = (source[0] + target[0] + NODE_WIDTH) / 2;
      const labelY = (source[1] + target[1] + NODE_HEIGHT) / 2 - 10;
      return `<g class="graph-edge${edge.unprepared ? ' unprepared' : ''}" role="button" tabindex="0" data-action="${action}-edge" data-id="${escape(edge.id)}"
          aria-pressed="${selected}" aria-label="${escape(label)}">
        <title>${escape(label)}</title>
        <path class="graph-edge-hit" d="${path}"/>
        <path class="graph-edge-line" d="${path}" marker-end="url(#${marker})"/>
        ${edge.label && target[0] > source[0] ? `<text class="graph-edge-label" x="${labelX}" y="${labelY}" text-anchor="middle">${escape(edge.label)}</text>` : ''}
      </g>`;
    }).join('')}
    ${nodes.map(node => {
      const [x, y] = positions.get(node.id);
      const selected = focus?.type === 'node' && focus.id === node.id;
      const title = Array.from(node.title || 'Untitled');
      const label = title.length > 19 ? title.slice(0, 18).join('') + '…' : title.join('');
      const tempo = node.performance_bpm ?? node.bpm;
      const bpm = tempo == null ? '— BPM' : `${Number(tempo).toLocaleString(undefined, { maximumFractionDigits: 1 })} BPM`;
      const metadata = [bpm, node.classification || node.performance_camelot || node.key_camelot].filter(Boolean).join(' · ');
      const accessibleName = node.position == null ? node.title : `${node.title}, track ${node.position + 1}`;
      return `<g class="graph-node" role="button" tabindex="0" data-action="${action}-node" data-id="${escape(node.id)}"
          aria-pressed="${selected}" aria-label="${escape(accessibleName)}">
        <title>${escape(node.title)}</title>
        <rect x="${x}" y="${y}" width="${NODE_WIDTH}" height="${NODE_HEIGHT}" rx="9"/>
        <svg x="${x + 12}" y="${y}" width="${NODE_WIDTH - 24}" height="${NODE_HEIGHT}" overflow="hidden">
          <text x="0" y="24" class="graph-node-title">${escape(label)}</text>
          <text x="0" y="43" class="graph-node-meta">${escape(metadata)}</text>
        </svg>
      </g>`;
    }).join('')}
  </svg>`;
}
