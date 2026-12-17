"use strict";
// Locus Hub: SPA sem build step. Rotas por hash.

const API = window.PADRAO_API_BASE || "";
const estado = {
  token: localStorage.getItem("lh_token"),
  usuario: null,
  naoLidos: 0,
  criticos: 0,
  dias: Number(localStorage.getItem("lh_dias")) || 30,
  lojas: null,
};

// ---------- utilidades ----------
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const brl = (v) => (v ?? 0).toLocaleString("pt-BR", { style: "currency", currency: "BRL" });
const brlCurto = (v) => (Math.abs(v) >= 1e6 ? `R$ ${(v / 1e6).toLocaleString("pt-BR", { maximumFractionDigits: 1 })} mi` : Math.abs(v) >= 1e3 ? `R$ ${(v / 1e3).toLocaleString("pt-BR", { maximumFractionDigits: 0 })} mil` : brl(v));
const int = (v) => (v ?? 0).toLocaleString("pt-BR");
const pct = (v, casas = 1) => (v == null ? "–" : (v * 100).toLocaleString("pt-BR", { maximumFractionDigits: casas }) + "%");
const dataBr = (iso) => (iso ? new Date(iso + "T12:00:00").toLocaleDateString("pt-BR", { day: "2-digit", month: "short" }) : "–");
const dataHora = (iso) => (iso ? new Date(iso + (iso.endsWith("Z") ? "" : "Z")).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" }) : "–");
const NIVEL = { critico: "Crítico", atencao: "Atenção", ok: "OK" };
const COR_NIVEL = { critico: "#ff8a65", atencao: "#f2c46d", ok: "#6fd3a0" };
const iniciais = (n) => (n || "?").split(" ").slice(0, 2).map((p) => p[0]).join("").toUpperCase();
const query = () => new URLSearchParams(location.hash.split("?")[1] || "");

const ICONES = {
  panorama: '<path d="M3 13h8V3H3zM13 21h8V11h-8zM3 21h8v-6H3zM13 3v6h8V3z"/>',
  dashboard: '<path d="M4 19V9M10 19V5M16 19v-7M22 19H2"/>',
  fila: '<path d="M9 6h11M9 12h11M9 18h11M4 6h.01M4 12h.01M4 18h.01"/>',
  mapa: '<path d="M12 21s-7-6.2-7-11.5A7 7 0 0 1 19 9.5C19 14.8 12 21 12 21Z"/><circle cx="12" cy="9.5" r="2.5"/>',
  avisos: '<path d="M6 8a6 6 0 1 1 12 0c0 7 3 8 3 8H3s3-1 3-8M10.3 21a1.9 1.9 0 0 0 3.4 0"/>',
  cardapio: '<path d="M4 4h16v16H4zM8 8h8M8 12h8M8 16h5"/>',
  onboarding: '<path d="M10 13a5 5 0 0 0 7.5.5l3-3a5 5 0 0 0-7-7l-1.7 1.7M14 11a5 5 0 0 0-7.5-.5l-3 3a5 5 0 0 0 7 7l1.7-1.7"/>',
  usuarios: '<circle cx="9" cy="8" r="4"/><path d="M2 21a7 7 0 0 1 14 0M17 4a4 4 0 0 1 0 8M22 21a7 7 0 0 0-4-6.3"/>',
  sync: '<path d="M21 12a9 9 0 0 1-15.5 6.2L3 16M3 12a9 9 0 0 1 15.5-6.2L21 8M21 3v5h-5M3 21v-5h5"/>',
  whats: '<path d="M21 12a9 9 0 0 1-13.4 7.9L3 21l1.2-4.4A9 9 0 1 1 21 12Z"/>',
  voltar: '<path d="m15 18-6-6 6-6"/>',
};
const ico = (n) => `<svg class="ico" viewBox="0 0 24 24" aria-hidden="true">${ICONES[n] || ""}</svg>`;

function variacao(v, { inverter = false, sufixo = " vs período anterior" } = {}) {
  if (v == null) return '<span class="var">–</span>';
  const bom = inverter ? v < 0 : v > 0;
  return `<span class="var ${v === 0 ? "" : bom ? "pos" : "neg"}">${v > 0 ? "▲" : v < 0 ? "▼" : ""} ${pct(Math.abs(v))}${sufixo}</span>`;
}

function toast(msg, erro = false) {
  const t = $("#toast");
  t.textContent = msg;
  t.className = "toast" + (erro ? " erro" : "");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => t.classList.add("hidden"), 4200);
}

// ---------- API com cache curto ----------
// Leituras ficam 60 s em memória: trocar de tela e voltar é instantâneo. Qualquer escrita limpa o cache.
const cache = new Map();
async function api(caminho, opcoes = {}) {
  const leitura = !opcoes.method || opcoes.method === "GET";
  if (leitura && !opcoes.semCache) {
    const c = cache.get(caminho);
    if (c && Date.now() - c.t < 60_000) return c.dados;
  }
  const r = await fetch(API + caminho, {
    ...opcoes,
    headers: { "Content-Type": "application/json", ...(estado.token ? { Authorization: `Bearer ${estado.token}` } : {}), ...(opcoes.headers || {}) },
    body: opcoes.body ? JSON.stringify(opcoes.body) : undefined,
  });
  if (r.status === 401 && caminho !== "/api/auth/login") {
    sair();
    throw new Error("Sua sessão expirou. Entre de novo.");
  }
  const dados = r.status === 204 ? null : await r.json().catch(() => null);
  if (!r.ok) {
    const det = dados?.detail;
    const e = new Error(typeof det === "string" ? det : det?.erro || (Array.isArray(det) ? det.map((d) => d.msg).join("; ") : `Erro ${r.status}`));
    e.detalhe = det;
    throw e;
  }
  if (leitura) cache.set(caminho, { t: Date.now(), dados });
  else cache.clear();
  return dados;
}

const podeEditar = () => ["admin", "gestor"].includes(estado.usuario?.papel);
const ehAdmin = () => estado.usuario?.papel === "admin";

// ---------- peças de tela ----------
function grafico(serie, campo = "faturamento") {
  if (!serie?.length) return vazio("Sem dados no período", "Assim que o iFood enviar as métricas, o gráfico aparece aqui.");
  const W = 900, H = 200, PE = 72, PD = 10, PT = 12, PB = 26;
  const vals = serie.map((p) => p[campo]);
  const max = Math.max(...vals) * 1.08 || 1;
  const x = (i) => PE + (i * (W - PE - PD)) / Math.max(1, serie.length - 1);
  const y = (v) => H - PB - (v / max) * (H - PT - PB);
  const pts = vals.map((v, i) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(" ");
  const linhas = [0, 0.25, 0.5, 0.75, 1].map((f) => {
    const v = max * f, yy = y(v).toFixed(1);
    return `<line x1="${PE}" x2="${W - PD}" y1="${yy}" y2="${yy}" stroke="#ffffff12"/><text x="${PE - 8}" y="${+yy + 4}" font-size="11" fill="#9ca4b3" text-anchor="end">${esc(brlCurto(v))}</text>`;
  }).join("");
  const marcas = [0, Math.floor(serie.length / 2), serie.length - 1].map((i) => `<text x="${x(i)}" y="${H - 6}" font-size="11" fill="#9ca4b3" text-anchor="${i === 0 ? "start" : i === serie.length - 1 ? "end" : "middle"}">${esc(dataBr(serie[i].data))}</text>`).join("");
  const id = "g" + Math.random().toString(36).slice(2, 7);
  return `<div class="grafico-caixa" data-grafico='${esc(JSON.stringify(serie.map((p) => [p.data, p[campo], p.pedidos ?? null])))}' data-x0="${PE}" data-x1="${W - PD}" data-w="${W}">
    <svg class="grafico" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" role="img" aria-label="Faturamento diário">
      <defs><linearGradient id="${id}" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="#7796f2" stop-opacity=".35"/><stop offset="1" stop-color="#7796f2" stop-opacity="0"/></linearGradient></defs>
      ${linhas}<polygon points="${PE},${H - PB} ${pts} ${x(vals.length - 1)},${H - PB}" fill="url(#${id})"/>
      <polyline points="${pts}" fill="none" stroke="#7796f2" stroke-width="2" vector-effect="non-scaling-stroke"/>
      <line class="cursor" x1="0" x2="0" y1="${PT}" y2="${H - PB}" stroke="#ffffff40" visibility="hidden" vector-effect="non-scaling-stroke"/>
      ${marcas}
    </svg><div class="grafico-dica hidden"></div></div>`;
}

function ligarGraficos(raiz) {
  $$("[data-grafico]", raiz).forEach((cx) => {
    const serie = JSON.parse(cx.dataset.grafico);
    const svg = $("svg", cx), dica = $(".grafico-dica", cx), cursor = $(".cursor", cx);
    const x0 = +cx.dataset.x0, x1 = +cx.dataset.x1, W = +cx.dataset.w;
    svg.addEventListener("mousemove", (e) => {
      const r = svg.getBoundingClientRect();
      const vx = ((e.clientX - r.left) / r.width) * W;
      const i = Math.max(0, Math.min(serie.length - 1, Math.round(((vx - x0) / (x1 - x0)) * (serie.length - 1))));
      const px = x0 + (i * (x1 - x0)) / Math.max(1, serie.length - 1);
      cursor.setAttribute("x1", px); cursor.setAttribute("x2", px); cursor.setAttribute("visibility", "visible");
      const [d, v, p] = serie[i];
      dica.innerHTML = `<strong>${esc(new Date(d + "T12:00:00").toLocaleDateString("pt-BR", { weekday: "short", day: "2-digit", month: "short" }))}</strong> · ${esc(brl(v))}${p != null ? ` · ${int(p)} pedidos` : ""}`;
      dica.style.left = `${(px / W) * r.width}px`;
      dica.style.top = "30px";
      dica.classList.remove("hidden");
    });
    svg.addEventListener("mouseleave", () => { dica.classList.add("hidden"); cursor.setAttribute("visibility", "hidden"); });
  });
}

const dica = (t) => `<span class="dica" title="${esc(t)}">?</span>`;

function kpis(resumo) {
  const a = resumo.atual, v = resumo.variacao;
  const c = (rot, val, vari, d) => `<div class="cartao kpi"><div class="rotulo">${rot}${d ? dica(d) : ""}</div><div class="valor">${val}</div>${vari}</div>`;
  return `<div class="grade g4">
    ${c("Faturamento", brl(a.faturamento), variacao(v.faturamento), "Soma do valor dos pedidos concluídos no período.")}
    ${c("Pedidos", int(a.pedidos), variacao(v.pedidos))}
    ${c("Ticket médio", brl(a.ticket), variacao(v.ticket), "Faturamento dividido pelo número de pedidos.")}
    ${c("Cancelamento", pct(a.cancelamento), variacao(v.cancelamento, { inverter: true }), "Pedidos cancelados sobre o total de pedidos. Acima de 5% acende atenção; acima de 10%, crítico.")}
    ${c("Avaliação média", a.nota ? a.nota.toLocaleString("pt-BR", { minimumFractionDigits: 1 }) + " ★" : "–", `<span class="var">${int(a.avaliacoes)} avaliações</span>`, "Média das notas dos clientes no iFood. Abaixo de 4,3 na semana acende atenção.")}
  </div>`;
}

const semaforo = (s, link = false) => `<div class="semaforo">${["critico", "atencao", "ok"].map((n) =>
  link ? `<a class="pill ${n}" href="#/fila?nivel=${n}">${s[n]} ${NIVEL[n].toLowerCase()}</a>` : `<span class="pill ${n}">${s[n]} ${NIVEL[n].toLowerCase()}</span>`).join("")}</div>`;

const vazio = (titulo, texto = "") => `<div class="vazio"><strong>${esc(titulo)}</strong>${esc(texto)}</div>`;

function esqueleto() {
  const b = (h, w = "100%") => `<div class="esqueleto" style="height:${h}px;width:${w}"></div>`;
  return `<div class="cabeca"><div style="width:100%;display:grid;gap:8px">${b(28, "260px")}${b(16, "420px")}</div></div>
    <div class="grade g4">${b(108)}${b(108)}${b(108)}${b(108)}${b(108)}</div><div class="mt">${b(240)}</div><div class="mt">${b(300)}</div>`;
}

// Tabela com ordenação por coluna e busca, toda no navegador.
function tabela(id, colunas, linhas, { ordem, busca, limite = 500, chave = "loja_id", vazioTxt = "Nenhuma loja encontrada." } = {}) {
  const st = (tabela._st[id] ||= { ordem: ordem || colunas.find((c) => c.ordem)?.campo, desc: true, filtro: "" });
  const f = st.filtro.trim().toLowerCase();
  let ls = f ? linhas.filter((l) => busca(l).toLowerCase().includes(f)) : [...linhas];
  const col = colunas.find((c) => c.campo === st.ordem);
  if (col) ls.sort((a, b) => {
    const va = col.valor ? col.valor(a) : a[col.campo], vb = col.valor ? col.valor(b) : b[col.campo];
    const r = va == null ? 1 : vb == null ? -1 : typeof va === "string" ? va.localeCompare(vb, "pt-BR") : va - vb;
    return st.desc ? -r : r;
  });
  const corpo = ls.slice(0, limite).map((l) => `<tr class="clicavel" data-loja="${l[chave]}">${colunas.map((c) => `<td class="${c.num ? "num" : ""}">${c.html(l)}</td>`).join("")}</tr>`).join("");
  return `<div class="tabela" data-tabela="${id}"><table><thead><tr>${colunas.map((c) => `<th class="${c.num ? "num" : ""}" ${c.ordem !== false ? `data-ordem="${c.campo}"` : ""}>${c.titulo}${st.ordem === c.campo ? ` <span class="seta">${st.desc ? "↓" : "↑"}</span>` : ""}</th>`).join("")}</tr></thead>
    <tbody>${corpo || `<tr><td colspan="${colunas.length}">${vazio(vazioTxt)}</td></tr>`}</tbody></table>
    ${ls.length > limite ? `<p class="nota">Mostrando ${limite} de ${ls.length}. Use a busca para achar uma loja.</p>` : ""}</div>`;
}
tabela._st = {};

function ligarTabela(raiz, id, redesenhar) {
  const st = tabela._st[id];
  $$(`[data-tabela="${id}"] th[data-ordem]`, raiz).forEach((th) => th.addEventListener("click", () => {
    if (st.ordem === th.dataset.ordem) st.desc = !st.desc; else { st.ordem = th.dataset.ordem; st.desc = true; }
    redesenhar();
  }));
  ligarLinhasLoja(raiz);
}

function ligarLinhasLoja(raiz) {
  $$("[data-loja]", raiz).forEach((tr) => tr.addEventListener("click", (e) => {
    if (e.target.closest("a,button,input")) return;
    location.hash = `#/loja/${tr.dataset.loja}`;
  }));
}

const COLS_RANKING = [
  { titulo: "Loja", campo: "nome", html: (l) => `${esc(l.nome)}<div class="sec-txt">${esc(l.uf)}${l.gestor ? " · " + esc(l.gestor) : ""}</div>` },
  { titulo: "Faturamento", campo: "faturamento", num: true, html: (l) => brl(l.faturamento) },
  { titulo: "Pedidos", campo: "pedidos", num: true, html: (l) => int(l.pedidos) },
  { titulo: "Ticket", campo: "ticket", num: true, html: (l) => brl(l.ticket) },
  { titulo: "Variação", campo: "variacao", num: true, html: (l) => variacao(l.variacao, { sufixo: "" }) },
];

function busca(campoTabela, placeholder = "Filtrar lojas") {
  return `<input type="search" placeholder="${placeholder}" data-filtro="${campoTabela}" value="${esc(tabela._st[campoTabela]?.filtro || "")}" aria-label="${placeholder}">`;
}
function ligarBusca(raiz, id, redesenhar) {
  const inp = $(`[data-filtro="${id}"]`, raiz);
  inp?.addEventListener("input", () => {
    (tabela._st[id] ||= { desc: true, filtro: "" }).filtro = inp.value;
    redesenhar();
  });
}

// Cartão com tabela que se redesenha sozinho (ordenar / filtrar sem refazer a tela).
function blocoTabela(el, id, gerar) {
  const caixa = $(`#${id}`, el);
  const desenhar = () => { caixa.innerHTML = gerar(); ligarTabela(caixa, id, desenhar); };
  desenhar();
  ligarBusca(el, id, desenhar);
}

// ---------- telas ----------
const TELAS = {
  async panorama(el) {
    const d = await api(`/api/panorama?dias=${estado.dias}`);
    el.innerHTML = `<div class="cabeca"><div><h1>Panorama</h1><p class="sub">Empresa inteira · ${d.total_lojas} lojas · ${dataBr(d.resumo.periodo.de)} a ${dataBr(d.resumo.periodo.ate)} (dados do iFood até ontem)</p></div>${semaforo(d.semaforo, true)}</div>
      ${kpis(d.resumo)}
      <div class="cartao mt"><div class="topo-cartao"><h2>Faturamento diário · 90 dias</h2><span class="nota">Passe o mouse para ver cada dia</span></div>${grafico(d.serie)}</div>
      <div class="cartao mt"><div class="topo-cartao"><h2>Por gestor</h2><span class="nota">Clique no semáforo para abrir a fila</span></div><div class="tabela"><table><thead><tr><th>Gestor</th><th class="num">Lojas</th><th class="num">Faturamento</th><th class="num">Variação</th><th class="num">Ticket</th><th class="num">Cancel.</th><th>Semáforo</th></tr></thead><tbody>
        ${d.por_gestor.map((g) => `<tr><td><strong>${esc(g.gestor)}</strong></td><td class="num">${g.lojas}</td><td class="num">${brl(g.atual.faturamento)}</td><td class="num">${variacao(g.variacao.faturamento, { sufixo: "" })}</td><td class="num">${brl(g.atual.ticket)}</td><td class="num">${pct(g.atual.cancelamento)}</td><td>${semaforo(g.semaforo)}</td></tr>`).join("")}
      </tbody></table></div></div>
      <div class="grade g2 mt">
        <div class="cartao"><h2>Maiores faturamentos</h2><div id="t-top"></div></div>
        <div class="cartao"><h2>Maiores quedas</h2><div id="t-quedas"></div></div>
      </div>`;
    const cols = COLS_RANKING.map((c) => ({ ...c, ordem: false }));
    $("#t-top", el).innerHTML = tabela("top", cols, d.ranking.slice(0, 10), { ordem: "-" });
    $("#t-quedas", el).innerHTML = tabela("quedas", cols, [...d.ranking].filter((r) => r.variacao != null).sort((a, b) => a.variacao - b.variacao).slice(0, 10), { ordem: "-" });
    ligarLinhasLoja(el);
    ligarGraficos(el);
  },

  async dashboard(el) {
    const d = await api(`/api/dashboard?dias=${estado.dias}`);
    const titulo = ehAdmin() ? "Dashboard" : estado.usuario.papel === "leitura" ? "Carteira" : "Minha carteira";
    el.innerHTML = `<div class="cabeca"><div><h1>${titulo}</h1><p class="sub">${d.total_lojas} lojas · ${dataBr(d.resumo.periodo.de)} a ${dataBr(d.resumo.periodo.ate)} (dados do iFood até ontem)</p></div>${semaforo(d.semaforo, true)}</div>
      ${kpis(d.resumo)}
      <div class="cartao mt"><div class="topo-cartao"><h2>Faturamento diário · 90 dias</h2><span class="nota">Passe o mouse para ver cada dia</span></div>${grafico(d.serie)}</div>
      <div class="cartao mt"><div class="topo-cartao"><h2>Lojas</h2><div class="filtros">${busca("carteira", "Filtrar por loja, UF ou gestor")}</div></div><div id="carteira"></div><p class="nota">Clique numa coluna para ordenar e numa loja para abrir.</p></div>`;
    blocoTabela(el, "carteira", () => tabela("carteira", COLS_RANKING, d.ranking, { busca: (l) => `${l.nome} ${l.uf} ${l.gestor || ""}`, ordem: "faturamento" }));
    ligarGraficos(el);
  },

  async fila(el) {
    const nivel = query().get("nivel") || "";
    const d = await api("/api/fila");
    const itens = nivel ? d.itens.filter((f) => f.nivel === nivel) : d.itens;
    el.innerHTML = `<div class="cabeca"><div><h1>Fila de trabalho</h1><p class="sub">Comece de cima: lojas ordenadas por gravidade, com o motivo por extenso. Loja fechada fora do horário não é problema.</p></div></div>
      <div class="cartao"><div class="topo-cartao"><div class="filtros">${["", "critico", "atencao", "ok"].map((n) => `<button class="sec ${n === nivel ? "ativo" : ""}" data-nivel="${n}">${n ? `<span class="pill ${n} semponto" style="padding:0">${NIVEL[n]}</span> ${d.contagem[n]}` : `Todas ${d.itens.length}`}</button>`).join("")}</div>
      <div class="filtros">${busca("fila", "Filtrar por loja, cidade ou gestor")}</div></div><div id="fila"></div></div>`;
    $$("[data-nivel]", el).forEach((b) => b.addEventListener("click", () => (location.hash = "#/fila" + (b.dataset.nivel ? `?nivel=${b.dataset.nivel}` : ""))));
    const cols = [
      { titulo: "Nível", campo: "_ordem", valor: (f) => -d.itens.indexOf(f), html: (f) => `<span class="pill ${f.nivel}">${NIVEL[f.nivel]}</span>` },
      { titulo: "Loja", campo: "nome", html: (f) => `<strong>${esc(f.nome)}</strong><div class="sec-txt">${esc(f.cidade)}/${esc(f.uf)}${f.gestor ? " · " + esc(f.gestor) : ""}</div>` },
      { titulo: "O que está acontecendo", campo: "motivos", ordem: false, html: (f) => `<ul class="motivos">${f.motivos.map((m) => `<li>${esc(m)}</li>`).join("")}</ul>` },
      { titulo: "Operação", campo: "status_texto", html: (f) => `<span class="pill neutro semponto">${esc(f.status_texto)}</span>` },
      { titulo: "Fat. 7 dias", campo: "fat_7d", num: true, html: (f) => brl(f.fat_7d) },
    ];
    blocoTabela(el, "fila", () => tabela("fila", cols, itens, { busca: (f) => `${f.nome} ${f.cidade} ${f.uf} ${f.gestor || ""}`, ordem: "_ordem", vazioTxt: "Nenhuma loja neste nível. Bom sinal." }));
  },

  async loja(el, id) {
    if (!id) { location.hash = "#/fila"; return; }
    const l = await api(`/api/lojas/${id}?dias=${estado.dias}`);
    definirMigalha(["Lojas", l.nome]);
    const editavel = podeEditar() && l.status_conexao === "conectada";
    const whats = (l.whatsapp || "").replace(/\D/g, "");
    el.innerHTML = `<div class="cabeca loja-cabeca"><div><a href="javascript:history.back()" class="nota" style="display:inline-flex;gap:4px;align-items:center">${ico("voltar")} Voltar</a>
        <h1>${esc(l.nome)}</h1><div class="meta"><span class="pill ${l.semaforo.nivel}">${NIVEL[l.semaforo.nivel]}</span><span class="pill neutro semponto">${esc(l.status_texto)}</span><span class="pill neutro semponto">${esc(l.segmento)}</span><span class="pill neutro semponto">${esc(l.cidade)}/${esc(l.uf)}</span></div></div>
      <div class="filtros"><a href="#/cardapio/${l.id}"><button>${ico("cardapio")} Cardápio</button></a>
        ${editavel ? `<button class="sec" id="btn-sync">${ico("sync")} Sincronizar</button>` : ""}
        ${whats ? `<a href="https://wa.me/${esc(whats)}" target="_blank" rel="noopener"><button class="sec">${ico("whats")} Falar com o responsável</button></a>` : ""}</div></div>
      <div class="alerta ${l.semaforo.nivel}"><strong>${l.semaforo.nivel === "ok" ? "Tudo certo com esta loja" : "Por que esta loja está em " + NIVEL[l.semaforo.nivel].toLowerCase()}</strong>
        ${l.semaforo.motivos.length ? `<ul class="motivos">${l.semaforo.motivos.map((m) => `<li>${esc(m)}</li>`).join("")}</ul>` : '<span class="nota">Sem quedas fora do normal, cancelamento e nota dentro do esperado.</span>'}</div>
      <div class="mt">${kpis(l.resumo)}</div>
      <div class="grade g2 mt" style="grid-template-columns:minmax(0,2fr) minmax(280px,1fr)">
        <div class="cartao"><div class="topo-cartao"><h2>Faturamento diário · 90 dias</h2></div>${grafico(l.serie)}</div>
        <div class="cartao"><h2>Dados da loja</h2><dl class="dl">
          <dt>Gestor</dt><dd>${esc(l.gestor || "–")}</dd><dt>Responsável</dt><dd>${esc(l.responsavel || "–")}</dd>
          <dt>WhatsApp</dt><dd>${esc(l.whatsapp || "–")}</dd><dt>Horário</dt><dd>${esc(l.horario.abre)} às ${esc(l.horario.fecha)}</dd>
          <dt>Conexão iFood</dt><dd>${esc({ pendente: "Pendente", convidada: "Convidada", conectada: "Conectada" }[l.status_conexao] || l.status_conexao)}</dd>
          <dt>Merchant ID</dt><dd class="sec-txt">${esc(l.merchant_id)}</dd><dt>Última sincronização</dt><dd>${dataHora(l.sincronizada_em)}</dd></dl></div>
      </div>`;
    ligarGraficos(el);
    $("#btn-sync", el)?.addEventListener("click", async (e) => {
      e.target.disabled = true;
      try { const r = await api(`/api/lojas/${l.id}/sync`, { method: "POST" }); toast(`Sincronizado: ${r.avisos_gerados} avisos novos`); atualizarContadores(); render(); }
      catch (err) { toast(err.message, true); e.target.disabled = false; }
    });
  },

  async cardapio(el, lojaId) {
    const lojas = await carregarLojas();
    const conectadas = lojas.filter((l) => l.status_conexao === "conectada");
    lojaId = lojaId || conectadas[0]?.id;
    if (!lojaId) { el.innerHTML = `<h1>Cardápio</h1>${vazio("Nenhuma loja na sua carteira")}`; return; }
    const opcoes = lojas.map((l) => `<option value="${l.id}" ${String(l.id) === String(lojaId) ? "selected" : ""}>${esc(l.nome)} (${esc(l.uf)})${l.status_conexao !== "conectada" ? " · não conectada" : ""}</option>`).join("");
    const [loja, cat] = await Promise.all([api(`/api/lojas/${lojaId}?dias=${estado.dias}`), api(`/api/lojas/${lojaId}/cardapio`)]);
    definirMigalha(["Cardápio", loja.nome]);
    const editavel = podeEditar() && loja.status_conexao === "conectada";
    el.innerHTML = `<div class="cabeca"><div><h1>Cardápio</h1><p class="sub">${cat.total_itens} itens · ${cat.pausados} pausados · <a href="#/loja/${loja.id}">ver a loja</a> <span class="pill ${loja.semaforo.nivel}">${NIVEL[loja.semaforo.nivel]}</span></p></div>
        <div class="filtros"><select id="sel-loja" aria-label="Escolher loja">${opcoes}</select><input type="search" id="filtro-item" placeholder="Buscar item" aria-label="Buscar item">${editavel ? `<button class="sec" id="btn-sync">${ico("sync")} Sincronizar</button>` : ""}</div></div>
      ${loja.status_conexao !== "conectada" ? `<div class="alerta atencao" style="margin-bottom:14px"><strong>Loja ainda não autorizou a Locus no iFood</strong><span>Gere o código de vínculo em <a href="#/onboarding">Onboarding</a> e envie ao responsável.</span></div>` : ""}
      ${editavel ? '<p class="nota" style="margin:-6px 0 12px">Mude o preço direto no campo, clique no nome para editar texto e use as caixas para pausar ou mudar preço em lote.</p>' : ""}
      <div class="cartao" id="lista">${cat.categorias.map((c) => `<div class="cat"><h2>${esc(c.nome)} <span class="nota">${c.itens.length} itens</span></h2>${c.itens.map((i) => linhaItem(i, editavel)).join("")}</div>`).join("") || vazio("Cardápio vazio")}</div>
      ${editavel ? `<div class="barra-lote hidden" id="lote"><strong id="lote-n"></strong>
        <button data-lote="UNAVAILABLE">Pausar</button><button class="sec" data-lote="AVAILABLE">Reativar</button>
        <span style="margin-left:auto" class="nota">Novo preço:</span><input id="lote-preco" type="number" step="0.01" min="0.01" style="width:110px"><button class="sec" id="lote-aplicar-preco">Aplicar</button>
        <button class="link" id="lote-limpar">Limpar seleção</button></div>` : ""}
      <p class="nota">Toda edição é registrada antes do envio ao iFood. Se o iFood recusar, a tela volta ao valor anterior. Editar nome ou descrição preserva complementos e preços por canal.</p>`;
    $("#sel-loja").addEventListener("change", (e) => (location.hash = `#/cardapio/${e.target.value}`));
    $("#filtro-item").addEventListener("input", (e) => {
      const f = e.target.value.trim().toLowerCase();
      $$("[data-item]", el).forEach((li) => li.classList.toggle("hidden", !!f && !li.textContent.toLowerCase().includes(f)));
      $$(".cat", el).forEach((c) => c.classList.toggle("hidden", !$$("[data-item]:not(.hidden)", c).length));
    });
    if (!editavel) return;
    $("#btn-sync").addEventListener("click", async (e) => {
      e.currentTarget.disabled = true;
      try { const r = await api(`/api/lojas/${lojaId}/sync`, { method: "POST" }); toast(`Sincronizado: ${r.avisos_gerados} avisos novos`); atualizarContadores(); render(); }
      catch (err) { toast(err.message, true); }
    });
    ligarItens(el);
  },

  async avisos(el) {
    const filtro = query().get("f") || "";
    const params = filtro === "nao_lidos" ? "?so_nao_lidos=true" : filtro ? `?origem=${filtro}` : "";
    const d = await api("/api/avisos" + params, { semCache: true });
    el.innerHTML = `<div class="cabeca"><div><h1>Central de avisos</h1><p class="sub">Toda mudança de cardápio e operação detectada nas lojas. O iFood não informa quem mudou pelo Portal do Parceiro: essas aparecem como Externo.</p></div></div>
      <div class="cartao"><div class="topo-cartao"><div class="filtros">${[["", "Todos"], ["nao_lidos", `Não lidos · ${d.nao_lidos}`], ["LOCUS", "Feitos pela Locus"], ["EXTERNO", "Externos"]].map(([v, t]) => `<button class="sec ${v === filtro ? "ativo" : ""}" data-f="${v}">${t}</button>`).join("")}</div>
      ${d.nao_lidos ? '<button class="link" id="ler-todos">Marcar todos como lidos</button>' : ""}</div>
      ${d.itens.length ? d.itens.map((a) => `<div class="aviso ${a.lido ? "" : "nao-lido"}" data-id="${a.id}"><span class="bolinha"></span>
        <div><div class="titulo">${esc(a.titulo)}</div><div class="sec-txt" style="font-size:13px">${esc(a.detalhe)}</div>
        <div class="meta"><a href="#/loja/${a.loja_id}">${esc(a.loja)}</a><span>${dataHora(a.criado_em)}</span>${a.origem === "LOCUS" ? `<span class="pill locus semponto">Locus · ${esc(a.autor || "")}</span>` : '<span class="pill neutro semponto">Externo · autor desconhecido</span>'}</div></div>
        <div>${a.lido ? "" : '<button class="sec" data-lido>Marcar lido</button>'}</div></div>`).join("") : vazio("Nada por aqui", filtro === "nao_lidos" ? "Você leu todos os avisos." : "")}</div>`;
    $$("[data-f]", el).forEach((b) => b.addEventListener("click", () => (location.hash = "#/avisos" + (b.dataset.f ? `?f=${b.dataset.f}` : ""))));
    $$("[data-lido]", el).forEach((b) => b.addEventListener("click", async () => {
      const av = b.closest("[data-id]");
      await api(`/api/avisos/${av.dataset.id}/lido`, { method: "POST" });
      av.classList.remove("nao-lido");
      b.remove();
      atualizarContadores();
    }));
    $("#ler-todos", el)?.addEventListener("click", async () => { await api("/api/avisos/lidos", { method: "POST", body: {} }); atualizarContadores(); render(); });
  },

  async onboarding(el) {
    const d = await api("/api/onboarding", { semCache: true });
    const rot = { pendente: "Pendente", convidada: "Convidada", conectada: "Conectada" };
    const cls = { pendente: "critico", convidada: "atencao", conectada: "ok" };
    const total = d.lojas.length || 1;
    el.innerHTML = `<div class="cabeca"><div><h1>Onboarding</h1><p class="sub">Cada lojista precisa autorizar a Locus no Portal do Parceiro do iFood. Gere o código, envie pelo WhatsApp e a liberação leva até 10 minutos.</p></div></div>
      <div class="grade g4">${Object.keys(rot).map((k) => `<div class="cartao kpi"><div class="rotulo"><span class="pill ${cls[k]}">${rot[k]}</span></div><div class="valor">${d.contagem[k]}</div><span class="var">${pct(d.contagem[k] / total, 0)} das lojas</span></div>`).join("")}</div>
      <div class="cartao mt"><div class="topo-cartao"><h2>Lojas</h2><div class="filtros">${busca("onb", "Filtrar lojas")}</div></div><div id="onb"></div></div>`;
    const cols = [
      { titulo: "Loja", campo: "nome", html: (l) => `<strong>${esc(l.nome)}</strong><div class="sec-txt">${esc(l.uf)}${l.gestor ? " · " + esc(l.gestor) : ""}</div>` },
      { titulo: "Responsável", campo: "responsavel", html: (l) => `${esc(l.responsavel)}<div class="sec-txt">${esc(l.whatsapp)}</div>` },
      { titulo: "Status", campo: "status_conexao", valor: (l) => ({ pendente: 2, convidada: 1, conectada: 0 }[l.status_conexao]), html: (l) => `<span class="pill ${cls[l.status_conexao]}">${rot[l.status_conexao]}</span>` },
      { titulo: "Código", campo: "codigo_vinculo", html: (l) => `${esc(l.codigo_vinculo || "–")}<div class="sec-txt">${l.codigo_gerado_em ? dataHora(l.codigo_gerado_em) : ""}</div>` },
      { titulo: "", campo: "acao", ordem: false, html: (l) => (podeEditar() && l.status_conexao !== "conectada" ? `<button class="sec" data-codigo="${l.id}">${l.codigo_vinculo ? "Novo código" : "Gerar código"}</button>` : "") },
    ];
    const ligar = () => $$("[data-codigo]", el).forEach((b) => b.addEventListener("click", async (e) => {
      e.stopPropagation();
      try {
        const r = await api(`/api/onboarding/${b.dataset.codigo}/codigo`, { method: "POST" });
        modal(`<h2>Código ${esc(r.codigo)}</h2><p class="nota">Mensagem pronta para o WhatsApp do responsável. Revise antes de enviar.</p><textarea id="msg">${esc(r.mensagem)}</textarea>
          <div class="acoes"><button class="sec" data-fechar>Fechar</button><button class="sec" id="copiar">Copiar</button>${r.whatsapp ? `<a href="https://wa.me/${esc(r.whatsapp)}?text=${encodeURIComponent(r.mensagem)}" target="_blank" rel="noopener"><button>${ico("whats")} Abrir WhatsApp</button></a>` : ""}</div>`,
          () => render());
        $("#copiar").addEventListener("click", () => { navigator.clipboard.writeText($("#msg").value); toast("Mensagem copiada"); });
      } catch (err) { toast(err.message, true); }
    }));
    const caixa = $("#onb", el);
    const desenhar = () => { caixa.innerHTML = tabela("onb", cols, d.lojas.map((l) => ({ ...l, loja_id: l.id })), { busca: (l) => `${l.nome} ${l.uf} ${l.gestor || ""} ${l.responsavel}`, ordem: "status_conexao" }); ligarTabela(caixa, "onb", desenhar); ligar(); };
    desenhar();
    ligarBusca(el, "onb", desenhar);
  },

  async mapa(el) {
    const [d] = await Promise.all([api(`/api/mapa?dias=${estado.dias}`), carregarLeaflet()]);
    const fNivel = new Set(["critico", "atencao", "ok"]);
    let fGestor = "", fSeg = "", metrica = "faturamento", selecionada = null;
    const gestores = [...new Set(d.lojas.map((l) => l.gestor).filter(Boolean))].sort();
    const segmentos = [...new Set(d.lojas.map((l) => l.segmento).filter(Boolean))].sort();
    const ufs = [...new Set(d.lojas.map((l) => l.uf))].sort();
    el.innerHTML = `<div class="cabeca"><div><h1>Mapa das lojas</h1><p class="sub">Cada ponto é uma loja: a cor é o semáforo e o tamanho é o faturamento dos últimos ${d.dias} dias. Clique num ponto ou na lista para ver os números.</p></div>
        <div class="estados">${ufs.map((u) => `<button class="sec" data-uf="${u}">${u} · ${d.lojas.filter((l) => l.uf === u).length}</button>`).join("")}<button class="sec" data-uf="">Ver tudo</button></div></div>
      <div class="cartao" style="margin-bottom:14px"><div class="filtros">
        ${["critico", "atencao", "ok"].map((n) => `<button class="sec ativo" data-fnivel="${n}"><span class="ponto-nivel ${n}" style="display:inline-block"></span> ${NIVEL[n]}</button>`).join("")}
        <select id="f-gestor" aria-label="Gestor"><option value="">Todos os gestores</option>${gestores.map((g) => `<option>${esc(g)}</option>`).join("")}</select>
        <select id="f-seg" aria-label="Segmento"><option value="">Todos os segmentos</option>${segmentos.map((g) => `<option>${esc(g)}</option>`).join("")}</select>
        <select id="f-metrica" aria-label="Tamanho do ponto"><option value="faturamento">Tamanho: faturamento</option><option value="pedidos">Tamanho: pedidos</option><option value="igual">Tamanho: igual</option></select>
        <span class="nota" id="contagem-mapa" style="margin-left:auto"></span></div></div>
      <div class="grade g-mapa"><div class="cartao" style="padding:8px"><div id="mapa-leaflet"></div></div>
        <div class="cartao" style="padding:10px"><input type="search" id="f-busca-mapa" placeholder="Buscar no mapa" aria-label="Buscar loja no mapa" style="margin-bottom:6px"><div class="lista-mapa" id="lista-mapa"></div></div></div>`;

    const L = window.L;
    const mapa = L.map($("#mapa-leaflet", el), { zoomControl: true, preferCanvas: true });
    L.tileLayer("https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png", {
      maxZoom: 18, subdomains: "abcd",
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> &copy; <a href="https://carto.com/attributions">CARTO</a>',
    }).addTo(mapa);
    const maxFat = Math.max(...d.lojas.map((l) => l.faturamento), 1);
    const maxPed = Math.max(...d.lojas.map((l) => l.pedidos), 1);
    const raio = (l) => (metrica === "igual" ? 7 : 5 + 15 * Math.sqrt((metrica === "pedidos" ? l.pedidos / maxPed : l.faturamento / maxFat) || 0));
    const popup = (l) => `<h3>${esc(l.nome)}</h3><div class="nota">${esc(l.segmento)} · ${esc(l.cidade)}/${esc(l.uf)}${l.gestor ? " · " + esc(l.gestor) : ""}</div>
      <div style="margin-top:8px"><span class="pill ${l.nivel}">${NIVEL[l.nivel]}</span> <span class="pill neutro semponto">${esc(l.status_texto)}</span></div>
      <div class="nota" style="margin-top:6px;color:#d6d9e2">${esc(l.motivo)}</div>
      <div class="numeros"><div><span class="nota">Faturamento ${d.dias}d</span><b>${brl(l.faturamento)}</b>${variacao(l.variacao, { sufixo: "" })}</div><div><span class="nota">Pedidos</span><b>${int(l.pedidos)}</b></div>
        <div><span class="nota">Ticket</span><b>${brl(l.ticket)}</b></div><div><span class="nota">Nota 7d · Cancel.</span><b>${l.nota_7d ? l.nota_7d.toLocaleString("pt-BR") + " ★" : "–"} · ${pct(l.cancelamento_7d)}</b></div></div>
      <div class="acoes-pop"><a href="#/loja/${l.loja_id}">Abrir loja →</a><a href="#/cardapio/${l.loja_id}">Cardápio</a></div>`;
    const marcadores = new Map();
    d.lojas.forEach((l) => {
      const m = L.circleMarker([l.lat, l.lon], { radius: raio(l), color: COR_NIVEL[l.nivel], weight: 1.5, fillColor: COR_NIVEL[l.nivel], fillOpacity: 0.45 })
        .bindPopup(popup(l), { maxWidth: 320 }).bindTooltip(esc(l.nome), { direction: "top", offset: [0, -6] });
      m.on("click", () => marcar(l.loja_id, false));
      marcadores.set(l.loja_id, { m, l });
    });

    const visiveis = () => {
      const f = ($("#f-busca-mapa", el).value || "").trim().toLowerCase();
      return d.lojas.filter((l) => fNivel.has(l.nivel) && (!fGestor || l.gestor === fGestor) && (!fSeg || l.segmento === fSeg)
        && (!f || `${l.nome} ${l.cidade} ${l.gestor || ""}`.toLowerCase().includes(f)));
    };
    const ordem = { critico: 0, atencao: 1, ok: 2 };
    function atualizar(ajustar = false) {
      const vs = visiveis();
      const ids = new Set(vs.map((l) => l.loja_id));
      marcadores.forEach(({ m, l }, id) => {
        m.setRadius(raio(l));
        if (ids.has(id)) m.addTo(mapa); else m.remove();
      });
      // críticos por cima
      vs.filter((l) => l.nivel !== "ok").forEach((l) => marcadores.get(l.loja_id).m.bringToFront());
      vs.filter((l) => l.nivel === "critico").forEach((l) => marcadores.get(l.loja_id).m.bringToFront());
      $("#contagem-mapa", el).textContent = `${vs.length} de ${d.lojas.length} lojas · ${brl(vs.reduce((s, l) => s + l.faturamento, 0))}`;
      $("#lista-mapa", el).innerHTML = vs.sort((a, b) => ordem[a.nivel] - ordem[b.nivel] || b.faturamento - a.faturamento).map((l) => `<div class="linha ${l.loja_id === selecionada ? "sel" : ""}" data-id="${l.loja_id}">
        <span class="ponto-nivel ${l.nivel}"></span><div><strong>${esc(l.nome)}</strong><div class="sec-txt">${esc(l.cidade)}/${esc(l.uf)} · ${esc(l.motivo)}</div></div><div class="num">${brlCurto(l.faturamento)}</div></div>`).join("") || vazio("Nenhuma loja com esses filtros");
      $$("#lista-mapa .linha", el).forEach((li) => li.addEventListener("click", () => marcar(Number(li.dataset.id), true)));
      if (ajustar && vs.length) mapa.fitBounds(L.latLngBounds(vs.map((l) => [l.lat, l.lon])).pad(0.15), { maxZoom: 13 });
    }
    function marcar(id, voar) {
      selecionada = id;
      const { m } = marcadores.get(id);
      if (voar) mapa.flyTo(m.getLatLng(), Math.max(mapa.getZoom(), 13), { duration: 0.6 });
      setTimeout(() => m.openPopup(), voar ? 650 : 0);
      $$("#lista-mapa .linha", el).forEach((li) => li.classList.toggle("sel", Number(li.dataset.id) === id));
      $(`#lista-mapa .linha[data-id="${id}"]`, el)?.scrollIntoView({ block: "nearest" });
    }
    $$("[data-fnivel]", el).forEach((b) => b.addEventListener("click", () => {
      const n = b.dataset.fnivel;
      fNivel.has(n) ? fNivel.delete(n) : fNivel.add(n);
      b.classList.toggle("ativo", fNivel.has(n));
      atualizar();
    }));
    $("#f-gestor", el).addEventListener("change", (e) => { fGestor = e.target.value; atualizar(true); });
    $("#f-seg", el).addEventListener("change", (e) => { fSeg = e.target.value; atualizar(true); });
    $("#f-metrica", el).addEventListener("change", (e) => { metrica = e.target.value; atualizar(); });
    $("#f-busca-mapa", el).addEventListener("input", () => atualizar());
    $$("[data-uf]", el).forEach((b) => b.addEventListener("click", () => {
      const ls = b.dataset.uf ? d.lojas.filter((l) => l.uf === b.dataset.uf) : d.lojas;
      mapa.flyToBounds(L.latLngBounds(ls.map((l) => [l.lat, l.lon])).pad(0.15), { duration: 0.8, maxZoom: 12 });
    }));
    // começa no estado com mais lojas
    const principal = ufs.map((u) => [u, d.lojas.filter((l) => l.uf === u).length]).sort((a, b) => b[1] - a[1])[0]?.[0];
    const inicio = d.lojas.filter((l) => l.uf === principal);
    if (inicio.length) mapa.fitBounds(L.latLngBounds(inicio.map((l) => [l.lat, l.lon])).pad(0.15), { maxZoom: 12 }); else mapa.setView([-14.2, -51.9], 4);
    atualizar();
    TELAS.mapa._mapa = mapa;
  },

  async usuarios(el) {
    const us = await api("/api/usuarios", { semCache: true });
    const gestores = us.filter((u) => u.papel === "gestor");
    el.innerHTML = `<div class="cabeca"><div><h1>Usuários</h1><p class="sub">Admin vê a empresa toda. Gestor vê só a própria carteira. Leitura vê a carteira do gestor vinculado, sem editar.</p></div><button id="novo">Novo usuário</button></div>
      <div class="cartao"><div class="tabela"><table><thead><tr><th>Nome</th><th>E-mail</th><th>Papel</th><th>Carteira</th><th class="num">Lojas</th><th>Ativo</th></tr></thead><tbody>
      ${us.map((u) => `<tr><td><div style="display:flex;gap:10px;align-items:center"><span class="avatar" style="width:28px;height:28px;font-size:11px">${esc(iniciais(u.nome))}</span><strong>${esc(u.nome)}</strong></div></td><td>${esc(u.email)}</td><td><span class="pill ${u.papel === "admin" ? "locus" : "neutro"} semponto">${esc(u.papel)}</span></td><td>${esc(u.carteira_de_id ? us.find((g) => g.id === u.carteira_de_id)?.nome : "–")}</td><td class="num">${u.papel === "gestor" ? u.lojas : ""}</td>
        <td>${u.id === estado.usuario.id ? '<span class="nota">você</span>' : `<input type="checkbox" data-ativo="${u.id}" ${u.ativo ? "checked" : ""} style="width:auto" aria-label="Usuário ativo">`}</td></tr>`).join("")}
      </tbody></table></div></div>`;
    $$("[data-ativo]", el).forEach((c) => c.addEventListener("change", async () => {
      try { await api(`/api/usuarios/${c.dataset.ativo}`, { method: "PATCH", body: { ativo: c.checked } }); toast(c.checked ? "Usuário reativado" : "Usuário desativado"); }
      catch (e) { c.checked = !c.checked; toast(e.message, true); }
    }));
    $("#novo").addEventListener("click", () => {
      modal(`<h2>Novo usuário</h2><form id="f-user" class="grade">
        <label>Nome<input name="nome" required></label><label>E-mail<input name="email" type="email" required autocapitalize="none"></label>
        <label>Senha inicial<input name="senha" type="password" minlength="8" required></label>
        <label>Papel<select name="papel"><option value="gestor">Gestor</option><option value="leitura">Leitura</option><option value="admin">Admin</option></select></label>
        <label>Carteira (só para leitura)<select name="carteira_de_id"><option value="">–</option>${gestores.map((g) => `<option value="${g.id}">${esc(g.nome)}</option>`).join("")}</select></label>
        <div class="acoes"><button type="button" class="sec" data-fechar>Cancelar</button><button>Criar</button></div></form>`);
      $("#f-user").addEventListener("submit", async (ev) => {
        ev.preventDefault();
        const f = Object.fromEntries(new FormData(ev.target));
        f.email = (f.email || "").trim();
        f.senha = (f.senha || "").trim();
        f.carteira_de_id = f.carteira_de_id ? Number(f.carteira_de_id) : null;
        try { await api("/api/usuarios", { method: "POST", body: f }); fecharModal(); toast("Usuário criado"); render(); }
        catch (e) { toast(e.message, true); }
      });
    });
  },
};

// ---------- cardápio: itens ----------
function linhaItem(i, editavel) {
  const meta = [i.complementos.length ? `${i.complementos.length} grupo(s) de complementos` : "", i.canais.length ? `preço por canal: ${i.canais.join(", ")}` : ""].filter(Boolean).join(" · ");
  const ativo = i.status === "AVAILABLE";
  return `<div class="item ${ativo ? "" : "pausado"}" data-item="${i.id}">
    <div>${editavel ? `<input type="checkbox" data-sel style="width:auto" aria-label="Selecionar ${esc(i.nome)}">` : ""}</div>
    <div><div class="nome" ${editavel ? 'data-editar title="Clique para editar nome e descrição" style="cursor:pointer"' : ""}>${esc(i.nome)}</div><div class="meta desc">${esc(i.descricao)}</div>${meta ? `<div class="meta">${esc(meta)}</div>` : ""}</div>
    <div>${editavel ? `<input class="preco" type="number" step="0.01" min="0.01" value="${i.preco.toFixed(2)}" data-preco aria-label="Preço">` : `<div class="num">${brl(i.preco)}</div>`}</div>
    <div>${editavel ? `<button class="sec" data-status style="width:100%">${ativo ? "Pausar" : "Reativar"}</button>` : `<span class="pill ${ativo ? "ok" : "neutro"}">${ativo ? "À venda" : "Pausado"}</span>`}</div></div>`;
}

function ligarItens(el) {
  const patch = async (linha, corpo, desfazer) => {
    try { await api(`/api/itens/${linha.dataset.item}`, { method: "PATCH", body: corpo }); toast("Salvo no iFood"); return true; }
    catch (e) { desfazer(); toast(e.message, true); return false; }
  };
  $$("[data-item]", el).forEach((linha) => {
    const preco = $("[data-preco]", linha);
    preco?.addEventListener("change", async () => {
      const anterior = preco.defaultValue;
      const v = Number(preco.value);
      if (!(v > 0)) { preco.value = anterior; return; }
      if (await patch(linha, { preco: v }, () => (preco.value = anterior))) preco.defaultValue = preco.value;
    });
    $("[data-status]", linha)?.addEventListener("click", async (ev) => {
      const b = ev.currentTarget;
      const pausar = b.textContent === "Pausar";
      const aplicar = (p) => { linha.classList.toggle("pausado", p); b.textContent = p ? "Reativar" : "Pausar"; };
      aplicar(pausar); // otimista: muda já; volta se o iFood recusar
      await patch(linha, { status: pausar ? "UNAVAILABLE" : "AVAILABLE" }, () => aplicar(!pausar));
    });
    $("[data-editar]", linha)?.addEventListener("click", () => {
      const nome = $(".nome", linha).textContent;
      const desc = $(".desc", linha).textContent;
      modal(`<h2>Editar item</h2><label>Nome<input id="ed-nome" maxlength="200" value="${esc(nome)}"></label><label>Descrição<textarea id="ed-desc" maxlength="1000">${esc(desc)}</textarea></label>
        <p class="nota">Complementos e preços por canal são preservados.</p><div class="acoes"><button class="sec" data-fechar>Cancelar</button><button id="ed-salvar">Salvar no iFood</button></div>`);
      $("#ed-nome").focus();
      $("#ed-salvar").addEventListener("click", async () => {
        const n = $("#ed-nome").value.trim(), d = $("#ed-desc").value.trim();
        if (!n) return toast("O nome não pode ficar vazio", true);
        fecharModal();
        $(".nome", linha).textContent = n;
        $(".desc", linha).textContent = d;
        await patch(linha, { nome: n, descricao: d }, () => { $(".nome", linha).textContent = nome; $(".desc", linha).textContent = desc; });
      });
    });
  });

  const barra = $("#lote");
  const selecionados = () => $$("[data-sel]:checked", el).map((c) => Number(c.closest("[data-item]").dataset.item));
  const atualizarBarra = () => {
    const n = selecionados().length;
    barra.classList.toggle("hidden", !n);
    $("#lote-n").textContent = `${n} ${n === 1 ? "item selecionado" : "itens selecionados"}`;
  };
  $$("[data-sel]", el).forEach((c) => c.addEventListener("change", atualizarBarra));
  $("#lote-limpar")?.addEventListener("click", () => { $$("[data-sel]", el).forEach((c) => (c.checked = false)); atualizarBarra(); });
  const resultadoLote = (r) => {
    if (r.falhas.length) toast(`${r.atualizados} atualizados, ${r.falhas.length} loja(s) com falha: ${r.falhas[0].erro}`, true);
    else toast(`${r.atualizados} itens atualizados no iFood`);
    render();
  };
  barra?.querySelectorAll("[data-lote]").forEach((b) => b.addEventListener("click", async () => {
    try { resultadoLote(await api("/api/itens/lote/status", { method: "PATCH", body: { item_ids: selecionados(), status: b.dataset.lote } })); }
    catch (e) { toast(e.message, true); }
  }));
  $("#lote-aplicar-preco")?.addEventListener("click", async () => {
    const v = Number($("#lote-preco").value);
    if (!(v > 0)) return toast("Informe um preço válido", true);
    try { resultadoLote(await api("/api/itens/lote/preco", { method: "PATCH", body: { itens: selecionados().map((id) => ({ item_id: id, preco: v })) } })); }
    catch (e) { toast(e.message, true); }
  });
}

// ---------- modal ----------
function modal(html, aoFechar) {
  fecharModal();
  const f = document.createElement("div");
  f.className = "modal-fundo";
  f.innerHTML = `<div class="modal" role="dialog" aria-modal="true">${html}</div>`;
  f._aoFechar = aoFechar;
  f.addEventListener("click", (e) => { if (e.target === f || e.target.closest("[data-fechar]")) fecharModal(); });
  document.body.appendChild(f);
}
function fecharModal() {
  const f = $(".modal-fundo");
  if (!f) return;
  f.remove();
  f._aoFechar?.();
}

// ---------- Leaflet (só carrega na tela do mapa) ----------
function carregarLeaflet() {
  if (window.L) return Promise.resolve();
  return (carregarLeaflet._p ||= new Promise((ok, falha) => {
    const css = document.createElement("link");
    css.rel = "stylesheet";
    css.href = "/static/assets/leaflet/leaflet.css";
    document.head.appendChild(css);
    const s = document.createElement("script");
    s.src = "/static/assets/leaflet/leaflet.js";
    s.onload = ok;
    s.onerror = () => { carregarLeaflet._p = null; falha(new Error("Não foi possível carregar o mapa. Verifique a internet e tente de novo.")); };
    document.head.appendChild(s);
  }));
}

// ---------- navegação ----------
const NOMES = { panorama: "Panorama", dashboard: "Minha carteira", fila: "Fila de trabalho", mapa: "Mapa", avisos: "Avisos", cardapio: "Cardápio", onboarding: "Onboarding", usuarios: "Usuários", loja: "Loja" };

function menu() {
  const grupos = [
    ["Visão geral", [ehAdmin() && ["panorama", "Panorama"], ["dashboard", ehAdmin() ? "Dashboard" : estado.usuario.papel === "leitura" ? "Carteira" : "Minha carteira"]]],
    ["Operação", [["fila", "Fila de trabalho", estado.criticos, "critico"], ["mapa", "Mapa"], ["avisos", "Avisos", estado.naoLidos]]],
    ["Lojas", [["cardapio", "Cardápio"], ["onboarding", "Onboarding"]]],
    ehAdmin() && ["Administração", [["usuarios", "Usuários"]]],
  ].filter(Boolean);
  const atual = location.hash.slice(2).split(/[/?]/)[0];
  $("#nav").innerHTML = grupos.map(([rot, itens]) => `<div class="grupo-nav"><div class="rot">${rot}</div>${itens.filter(Boolean).map(([k, t, n, cls]) =>
    `<a href="#/${k}" class="${k === atual ? "ativo" : ""}" ${k === atual ? 'aria-current="page"' : ""}>${ico(k)}${t}${n ? `<span class="contador ${cls || ""}">${n}</span>` : ""}</a>`).join("")}</div>`).join("");
}

function definirMigalha(partes) {
  $("#migalha").innerHTML = partes.map((p, i) => (i === partes.length - 1 ? `<strong>${esc(p)}</strong>` : esc(p))).join(" / ");
}

function barraPeriodo(rota) {
  const usa = ["panorama", "dashboard", "mapa", "loja"].includes(rota);
  $("#periodo").classList.toggle("hidden", !usa);
  $("#periodo").innerHTML = [7, 30, 90].map((d) => `<button class="${d === estado.dias ? "ativo" : ""}" data-dias="${d}" title="Últimos ${d} dias">${d}d</button>`).join("");
  $$("#periodo [data-dias]").forEach((b) => b.addEventListener("click", () => {
    estado.dias = Number(b.dataset.dias);
    localStorage.setItem("lh_dias", estado.dias);
    render();
  }));
}

async function atualizarContadores() {
  try {
    const [av, fila] = await Promise.all([api("/api/avisos?so_nao_lidos=true&limite=1", { semCache: true }), api("/api/fila")]);
    estado.naoLidos = av.nao_lidos;
    estado.criticos = fila.contagem.critico;
    menu();
  } catch { /* contadores são opcionais */ }
}

async function carregarLojas() {
  return (estado.lojas = await api("/api/lojas"));
}

async function render() {
  const [rota, param] = location.hash.slice(2).split("?")[0].split("/");
  const padrao = ehAdmin() ? "panorama" : "dashboard";
  const tela = TELAS[rota] && (rota !== "panorama" || ehAdmin()) && (rota !== "usuarios" || ehAdmin()) ? rota : null;
  if (!tela) { location.hash = `#/${padrao}`; return; }
  TELAS.mapa._mapa?.remove();
  TELAS.mapa._mapa = null;
  menu();
  barraPeriodo(tela);
  definirMigalha([NOMES[tela] || tela]);
  $("#lateral").classList.remove("aberta");
  const el = $("#tela");
  // Cada render ganha a própria caixa: se o usuário trocar de tela no meio do carregamento,
  // a resposta atrasada cai numa caixa que já saiu da página e não sobrescreve nada.
  const caixa = document.createElement("div");
  caixa.innerHTML = esqueleto();
  el.replaceChildren(caixa);
  window.scrollTo(0, 0);
  try {
    await TELAS[tela](caixa, param);
    if (tela === "mapa") TELAS.mapa._mapa?.invalidateSize();
  } catch (e) {
    caixa.innerHTML = `<div class="cartao">${vazio("Não foi possível carregar esta tela", e.message)}<div class="acoes" style="justify-content:center"><button data-tentar>Tentar de novo</button></div></div>`;
    $("[data-tentar]", caixa).addEventListener("click", () => { cache.clear(); render(); });
  }
}

// ---------- busca global ----------
function ligarBuscaGlobal() {
  const inp = $("#busca"), res = $("#resultados");
  let sel = 0, achadas = [];
  const fechar = () => res.classList.add("hidden");
  const mostrar = async () => {
    const f = inp.value.trim().toLowerCase();
    if (!f) return fechar();
    const lojas = estado.lojas || (await carregarLojas().catch(() => []));
    achadas = lojas.filter((l) => `${l.nome} ${l.cidade} ${l.uf} ${l.gestor || ""}`.toLowerCase().includes(f)).slice(0, 8);
    sel = 0;
    res.innerHTML = achadas.length ? achadas.map((l, i) => `<a href="#/loja/${l.id}" class="${i === sel ? "sel" : ""}" role="option"><span>${esc(l.nome)}</span><span class="sec-txt">${esc(l.cidade)}/${esc(l.uf)}</span></a>`).join("") : '<div class="nota" style="padding:10px">Nenhuma loja encontrada</div>';
    res.classList.remove("hidden");
  };
  inp.addEventListener("input", mostrar);
  inp.addEventListener("focus", mostrar);
  inp.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      sel = (sel + (e.key === "ArrowDown" ? 1 : -1) + achadas.length) % Math.max(1, achadas.length);
      $$("a", res).forEach((a, i) => a.classList.toggle("sel", i === sel));
    } else if (e.key === "Enter" && achadas[sel]) {
      location.hash = `#/loja/${achadas[sel].id}`;
      inp.value = ""; fechar(); inp.blur();
    } else if (e.key === "Escape") { inp.value = ""; fechar(); inp.blur(); }
  });
  res.addEventListener("click", () => { inp.value = ""; fechar(); });
  document.addEventListener("click", (e) => { if (!e.target.closest(".busca")) fechar(); });
  document.addEventListener("keydown", (e) => {
    if (e.key === "/" && !e.target.closest("input,textarea,select")) { e.preventDefault(); inp.focus(); }
    if (e.key === "Escape") fecharModal();
  });
}

// ---------- sessão ----------
function sair() {
  estado.token = null;
  estado.usuario = null;
  estado.lojas = null;
  cache.clear();
  localStorage.removeItem("lh_token");
  $("#app").classList.add("hidden");
  $("#login").classList.remove("hidden");
  setTimeout(() => $("#login-form input[name=email]")?.focus(), 0);
}

async function entrar() {
  estado.usuario = await api("/api/auth/me", { semCache: true });
  $("#quem-nome").textContent = estado.usuario.nome;
  $("#quem-papel").textContent = estado.usuario.papel;
  $("#quem-iniciais").textContent = iniciais(estado.usuario.nome);
  $("#login").classList.add("hidden");
  $("#app").classList.remove("hidden");
  await render();
  atualizarContadores();
  carregarLojas().catch(() => {});
}

$("#login-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const f = Object.fromEntries(new FormData(ev.target));
  f.email = (f.email || "").trim();
  f.senha = (f.senha || "").trim();
  const b = $("button[type=submit]", ev.target);
  b.disabled = true;
  b.textContent = "Entrando…";
  try {
    const r = await api("/api/auth/login", { method: "POST", body: f });
    estado.token = r.token;
    localStorage.setItem("lh_token", r.token);
    $("#login-erro").textContent = "";
    await entrar();
  } catch (e) { $("#login-erro").textContent = e.message; }
  finally { b.disabled = false; b.textContent = "Entrar"; }
});
$("#ver-senha").addEventListener("click", () => {
  const i = $("#login-form input[name=senha]");
  i.type = i.type === "password" ? "text" : "password";
});
$("#sair").addEventListener("click", sair);
$("#abrir-menu").addEventListener("click", () => $("#lateral").classList.toggle("aberta"));
window.addEventListener("hashchange", () => { $("#busca").value = ""; $("#resultados").classList.add("hidden"); if (estado.usuario) render(); });
ligarBuscaGlobal();

if (estado.token) entrar().catch(sair);
else sair();
