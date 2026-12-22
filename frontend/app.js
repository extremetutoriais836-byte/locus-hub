"use strict";
// Locus Hub: SPA sem build step. Rotas por hash.
// A experiência é pensada em torno de uma pergunta: "qual loja precisa de mim agora e o que eu faço?".

const API = window.PADRAO_API_BASE || "";
const estado = {
  token: localStorage.getItem("lh_token"),
  usuario: null,
  naoLidos: 0,
  aFazer: 0,
  pedidos: 0,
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
const comoData = (iso) => new Date(iso + (/Z|[+-]\d\d:\d\d$/.test(iso) ? "" : "Z"));
const dataHora = (iso) => (iso ? comoData(iso).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" }) : "–");
const NIVEL = { critico: "Crítico", atencao: "Atenção", ok: "Tudo certo" };
const temaAtual = () => (document.documentElement.dataset.tema === "escuro" ? "escuro" : "claro");
const corTema = (nome) => getComputedStyle(document.documentElement).getPropertyValue("--" + nome).trim();
const COR_NIVEL = new Proxy({}, { get: (_, n) => (temaAtual() === "escuro" ? { critico: "#ff8a65", atencao: "#f2c46d", ok: "#6fd3a0" } : { critico: "#d9501c", atencao: "#c98f00", ok: "#1f9d62" })[n] });
const PAPEL = { admin: "Administrador", gestor: "Gestor de carteira", leitura: "Leitura" };
const CONEXAO = { pendente: "Não conectada", convidada: "Convite enviado", conectada: "Conectada" };
const iniciais = (n) => (n || "?").split(" ").slice(0, 2).map((p) => p[0]).join("").toUpperCase();
const primeiroNome = (n) => (n || "").trim().split(" ")[0];
const query = () => new URLSearchParams(location.hash.split("?")[1] || "");
const plural = (n, um, varios) => `${int(n)} ${n === 1 ? um : varios}`;

function haQuanto(iso) {
  if (!iso) return "–";
  const d = comoData(iso), min = Math.round((Date.now() - d) / 60000);
  if (min < 1) return "agora";
  if (min < 60) return `há ${min} min`;
  if (min < 60 * 24) return `há ${Math.round(min / 60)} h`;
  const dias = Math.round(min / 1440);
  if (dias === 1) return "ontem";
  if (dias < 30) return `há ${dias} dias`;
  return d.toLocaleDateString("pt-BR", { day: "2-digit", month: "short" });
}

function rotuloDia(iso) {
  const d = comoData(iso), hoje = new Date(), ontem = new Date(Date.now() - 864e5);
  if (d.toDateString() === hoje.toDateString()) return "Hoje";
  if (d.toDateString() === ontem.toDateString()) return "Ontem";
  return d.toLocaleDateString("pt-BR", { weekday: "long", day: "numeric", month: "long" });
}

const ICONES = {
  inicio: '<path d="M3 11.5 12 4l9 7.5M5 10v10h5v-6h4v6h5V10"/>',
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
  seta: '<path d="M5 12h14M13 6l6 6-6 6"/>',
  ok: '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
  nota: '<path d="M4 20h4L19 9l-4-4L4 16zM13.5 6.5l4 4"/>',
  mao: '<path d="M12 21a8 8 0 0 1-8-8V8a1.5 1.5 0 0 1 3 0v4V5.5a1.5 1.5 0 0 1 3 0V11 4.5a1.5 1.5 0 0 1 3 0V11 6.5a1.5 1.5 0 0 1 3 0V13l1.3-1.7a1.6 1.6 0 0 1 2.6 1.9L17 19a5 5 0 0 1-5 2Z"/>',
  menu: '<path d="M4 6h16M4 12h16M4 18h16"/>',
  isca: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1.5"/>',
  vendas: '<path d="M3 17l6-6 4 4 8-8M15 7h6v6"/>',
  homologacao: '<path d="M12 3 4 6v6c0 5 3.5 8 8 9 4.5-1 8-4 8-9V6zM8.5 12l2.5 2.5 5-5"/>',
  noticias: '<path d="M4 5h13v14a2 2 0 0 0 2 2H6a2 2 0 0 1-2-2zM17 9h3v10a2 2 0 0 1-2 2M8 9h5v4H8zM8 17h5"/>',
  sol: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
  lua: '<path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5Z"/>',
  relogio: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
};
const ico = (n) => `<svg class="ico" viewBox="0 0 24 24" aria-hidden="true">${ICONES[n] || ""}</svg>`;

function variacao(v, { inverter = false, sufixo = "" } = {}) {
  if (v == null) return '<span class="var">sem comparação</span>';
  const bom = inverter ? v < 0 : v > 0;
  return `<span class="var ${v === 0 ? "" : bom ? "pos" : "neg"}">${v > 0 ? "▲" : v < 0 ? "▼" : ""} ${pct(Math.abs(v))}${sufixo}</span>`;
}

// Mensagem curta no canto. `acao` vira um botão (ex.: Desfazer) e segura a mensagem por mais tempo.
function toast(msg, opcoes = {}) {
  const { erro = false, acao = null } = typeof opcoes === "boolean" ? { erro: opcoes } : opcoes;
  const t = $("#toast");
  t.innerHTML = `<span>${esc(msg)}</span>${acao ? `<button class="link" id="toast-acao">${esc(acao.rotulo)}</button>` : ""}`;
  t.className = "toast" + (erro ? " erro" : "");
  if (acao) $("#toast-acao").addEventListener("click", () => { t.classList.add("hidden"); acao.fn(); });
  clearTimeout(toast._t);
  toast._t = setTimeout(() => t.classList.add("hidden"), acao ? 8000 : erro ? 6500 : 4200);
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
  let r;
  try {
    r = await fetch(API + caminho, {
      ...opcoes,
      headers: { "Content-Type": "application/json", ...(estado.token ? { Authorization: `Bearer ${estado.token}` } : {}), ...(opcoes.headers || {}) },
      body: opcoes.body ? JSON.stringify(opcoes.body) : undefined,
    });
  } catch {
    throw new Error("Sem conexão com o Locus Hub. Confira sua internet e tente de novo.");
  }
  if (r.status === 401 && caminho !== "/api/auth/login") {
    sair("Sua sessão expirou. Entre de novo para continuar de onde parou.");
    throw new Error("Sua sessão expirou.");
  }
  const dados = r.status === 204 ? null : await r.json().catch(() => null);
  if (!r.ok) {
    const det = dados?.detail;
    const e = new Error(typeof det === "string" ? det : det?.erro || (Array.isArray(det) ? "Confira os campos preenchidos e tente de novo." : `Algo deu errado (erro ${r.status}). Tente de novo em instantes.`));
    e.detalhe = det;
    throw e;
  }
  if (leitura) cache.set(caminho, { t: Date.now(), dados });
  else cache.clear();
  return dados;
}

const podeEditar = () => ["admin", "gestor"].includes(estado.usuario?.papel);
const ehAdmin = () => estado.usuario?.papel === "admin";
const nomeCarteira = () => (ehAdmin() ? "Todas as lojas" : estado.usuario?.papel === "leitura" ? "Carteira" : "Minha carteira");

// ---------- peças de tela ----------
// O gráfico mostra sempre 90 dias; a faixa destacada é o período escolhido no topo.
function grafico(serie, dias = 0) {
  if (!serie?.length) return vazio("Sem dados no período", "Assim que o iFood enviar as métricas, o gráfico aparece aqui.");
  // No celular o desenho é mais estreito, para os números do eixo não ficarem espremidos.
  const estreito = window.innerWidth < 700;
  const W = estreito ? 420 : 900, H = 200, PE = estreito ? 58 : 72, PD = 10, PT = 12, PB = 26;
  const vals = serie.map((p) => p.faturamento);
  const max = Math.max(...vals) * 1.08 || 1;
  const x = (i) => PE + (i * (W - PE - PD)) / Math.max(1, serie.length - 1);
  const y = (v) => H - PB - (v / max) * (H - PT - PB);
  const pts = vals.map((v, i) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(" ");
  const linhas = [0, 0.25, 0.5, 0.75, 1].map((f) => {
    const v = max * f, yy = y(v).toFixed(1);
    return `<line x1="${PE}" x2="${W - PD}" y1="${yy}" y2="${yy}" style="stroke:var(--grade)"/><text x="${PE - 8}" y="${+yy + 4}" font-size="11" style="fill:var(--fraco)" text-anchor="end">${esc(brlCurto(v))}</text>`;
  }).join("");
  const marcas = [0, Math.floor(serie.length / 2), serie.length - 1].map((i) => `<text x="${x(i)}" y="${H - 6}" font-size="11" style="fill:var(--fraco)" text-anchor="${i === 0 ? "start" : i === serie.length - 1 ? "end" : "middle"}">${esc(dataBr(serie[i].data))}</text>`).join("");
  const ini = dias && dias < serie.length ? x(serie.length - dias) : null;
  const faixa = ini != null ? `<rect x="${ini.toFixed(1)}" y="${PT}" width="${(W - PD - ini).toFixed(1)}" height="${H - PT - PB}" fill="#7796f214"/><line x1="${ini.toFixed(1)}" x2="${ini.toFixed(1)}" y1="${PT}" y2="${H - PB}" stroke="#7796f266" stroke-dasharray="3 4" vector-effect="non-scaling-stroke"/>` : "";
  const id = "g" + Math.random().toString(36).slice(2, 7);
  return `<div class="grafico-caixa" data-grafico='${esc(JSON.stringify(serie.map((p) => [p.data, p.faturamento, p.pedidos ?? null])))}' data-x0="${PE}" data-x1="${W - PD}" data-w="${W}">
    <svg class="grafico" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" role="img" aria-label="Faturamento por dia nos últimos 90 dias">
      <defs><linearGradient id="${id}" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="#7796f2" stop-opacity=".35"/><stop offset="1" stop-color="#7796f2" stop-opacity="0"/></linearGradient></defs>
      ${linhas}${faixa}<polygon points="${PE},${H - PB} ${pts} ${x(vals.length - 1)},${H - PB}" fill="url(#${id})"/>
      <polyline points="${pts}" fill="none" stroke="#7796f2" stroke-width="2" vector-effect="non-scaling-stroke"/>
      <line class="cursor" x1="0" x2="0" y1="${PT}" y2="${H - PB}" style="stroke:var(--linha-forte)" visibility="hidden" vector-effect="non-scaling-stroke"/>
      ${marcas}
    </svg><div class="grafico-dica hidden"></div></div>`;
}
const tituloGrafico = (dias) => `<div class="topo-cartao"><h2>Faturamento por dia</h2><span class="nota">Últimos 90 dias${dias < 90 ? `. A faixa azul são os ${dias} dias escolhidos no topo` : ""}. Passe o dedo ou o mouse para ver cada dia.</span></div>`;

function ligarGraficos(raiz) {
  $$("[data-grafico]", raiz).forEach((cx) => {
    const serie = JSON.parse(cx.dataset.grafico);
    const svg = $("svg", cx), dicaEl = $(".grafico-dica", cx), cursor = $(".cursor", cx);
    const x0 = +cx.dataset.x0, x1 = +cx.dataset.x1, W = +cx.dataset.w;
    const mover = (clientX) => {
      const r = svg.getBoundingClientRect();
      const vx = ((clientX - r.left) / r.width) * W;
      const i = Math.max(0, Math.min(serie.length - 1, Math.round(((vx - x0) / (x1 - x0)) * (serie.length - 1))));
      const px = x0 + (i * (x1 - x0)) / Math.max(1, serie.length - 1);
      cursor.setAttribute("x1", px); cursor.setAttribute("x2", px); cursor.setAttribute("visibility", "visible");
      const [d, v, p] = serie[i];
      dicaEl.innerHTML = `<strong>${esc(new Date(d + "T12:00:00").toLocaleDateString("pt-BR", { weekday: "short", day: "2-digit", month: "short" }))}</strong> · ${esc(brl(v))}${p != null ? ` · ${int(p)} pedidos` : ""}`;
      dicaEl.style.left = `${Math.max(90, Math.min(r.width - 90, (px / W) * r.width))}px`;
      dicaEl.style.top = "30px";
      dicaEl.classList.remove("hidden");
    };
    const sumir = () => { dicaEl.classList.add("hidden"); cursor.setAttribute("visibility", "hidden"); };
    svg.addEventListener("mousemove", (e) => mover(e.clientX));
    svg.addEventListener("touchmove", (e) => mover(e.touches[0].clientX), { passive: true });
    svg.addEventListener("touchstart", (e) => mover(e.touches[0].clientX), { passive: true });
    svg.addEventListener("mouseleave", sumir);
    svg.addEventListener("touchend", () => setTimeout(sumir, 1500));
  });
}

// Explicação curta que abre ao passar o mouse, ao focar e ao tocar (funciona no celular).
const dica = (t) => `<button type="button" class="dica" data-dica="${esc(t)}" aria-label="${esc(t)}">?</button>`;

function kpis(resumo) {
  const a = resumo.atual, v = resumo.variacao, n = resumo.periodo.dias;
  const comp = ` vs ${n} dias antes`;
  const c = (rot, val, vari, d) => `<div class="cartao kpi"><div class="rotulo">${rot}${d ? dica(d) : ""}</div><div class="valor">${val}</div>${vari}</div>`;
  return `<div class="grade g4">
    ${c("Faturamento", brl(a.faturamento), variacao(v.faturamento, { sufixo: comp }), "Soma do valor dos pedidos concluídos no período.")}
    ${c("Pedidos", int(a.pedidos), variacao(v.pedidos, { sufixo: comp }))}
    ${c("Ticket médio", brl(a.ticket), variacao(v.ticket, { sufixo: comp }), "Quanto cada pedido vale em média: faturamento dividido pelo número de pedidos.")}
    ${c("Cancelamento", pct(a.cancelamento), variacao(v.cancelamento, { inverter: true, sufixo: comp }), "De cada 100 pedidos, quantos foram cancelados. Acima de 5% a loja entra em atenção; acima de 10%, em crítico.")}
    ${c("Avaliação média", a.nota ? a.nota.toLocaleString("pt-BR", { minimumFractionDigits: 1 }) + " ★" : "–", `<span class="var">${int(a.avaliacoes)} avaliações</span>`, "Média das notas dos clientes no iFood. Abaixo de 4,3 na semana a loja entra em atenção.")}
  </div>`;
}

const semaforo = (s, link = false) => `<div class="semaforo">${["critico", "atencao", "ok"].map((n) => {
  const txt = `${s[n]} ${n === "ok" ? "tudo certo" : NIVEL[n].toLowerCase()}`;
  return link ? `<a class="pill ${n}" href="#/fila?${n === "ok" ? "aba=ok" : "nivel=" + n}">${txt}</a>` : `<span class="pill ${n}">${txt}</span>`;
}).join("")}</div>`;

const vazio = (titulo, texto = "", acao = "") => `<div class="vazio"><strong>${esc(titulo)}</strong>${esc(texto)}${acao}</div>`;

function esqueleto() {
  const b = (h, w = "100%") => `<div class="esqueleto" style="height:${h}px;width:${w}"></div>`;
  return `<div class="cabeca"><div style="width:100%;display:grid;gap:8px">${b(28, "260px")}${b(16, "min(420px,90%)")}</div></div>
    <div class="grade g4">${b(96)}${b(96)}${b(96)}</div><div class="mt">${b(180)}</div><div class="mt">${b(180)}</div>`;
}

// Tabela com ordenação por coluna e busca, toda no navegador. No celular cada linha vira um cartão.
function tabela(id, colunas, linhas, { ordem, busca, limite = 500, chave = "loja_id", vazioTxt = "Nenhuma loja encontrada." } = {}) {
  const st = (tabela._st[id] ||= { ordem: ordem || colunas.find((c) => c.ordem)?.campo, desc: true, filtro: "" });
  const f = st.filtro.trim().toLowerCase();
  let ls = f && busca ? linhas.filter((l) => busca(l).toLowerCase().includes(f)) : [...linhas];
  const col = colunas.find((c) => c.campo === st.ordem);
  if (col) ls.sort((a, b) => {
    const va = col.valor ? col.valor(a) : a[col.campo], vb = col.valor ? col.valor(b) : b[col.campo];
    const r = va == null ? 1 : vb == null ? -1 : typeof va === "string" ? va.localeCompare(vb, "pt-BR") : va - vb;
    return st.desc ? -r : r;
  });
  const corpo = ls.slice(0, limite).map((l) => `<tr class="clicavel" data-loja="${l[chave]}">${colunas.map((c) => `<td class="${c.num ? "num" : ""}" data-rot="${esc(c.titulo)}">${c.html(l)}</td>`).join("")}</tr>`).join("");
  return `<div class="tabela" data-tabela="${id}"><table class="empilha"><thead><tr>${colunas.map((c) => `<th class="${c.num ? "num" : ""}" ${c.ordem !== false ? `data-ordem="${c.campo}" title="Ordenar por ${esc(c.titulo.toLowerCase())}"` : ""}>${c.titulo}${st.ordem === c.campo ? ` <span class="seta">${st.desc ? "↓" : "↑"}</span>` : ""}</th>`).join("")}</tr></thead>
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
  $$("tr[data-loja]", raiz).forEach((tr) => tr.addEventListener("click", (e) => {
    if (e.target.closest("a,button,input,select")) return;
    location.hash = `#/loja/${tr.dataset.loja}`;
  }));
}

const linkLoja = (id, nome) => `<a class="nome-loja" href="#/loja/${id}">${esc(nome)}</a>`;
const subLoja = (l) => [l.cidade ? `${l.cidade}/${l.uf}` : l.uf, ehAdmin() ? l.gestor : null].filter(Boolean).map(esc).join(" · ");

const COLS_RANKING = () => [
  { titulo: "Loja", campo: "nome", html: (l) => `${linkLoja(l.loja_id, l.nome)}<div class="sec-txt">${subLoja(l)}</div>` },
  { titulo: "Faturamento", campo: "faturamento", num: true, html: (l) => brl(l.faturamento) },
  { titulo: "Pedidos", campo: "pedidos", num: true, html: (l) => int(l.pedidos) },
  { titulo: "Ticket médio", campo: "ticket", num: true, html: (l) => brl(l.ticket) },
  { titulo: "Variação", campo: "variacao", num: true, html: (l) => variacao(l.variacao) },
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

// ---------- loja que precisa de atenção: motivo, o que fazer e quem está cuidando ----------
const FRASE_WHATS = {
  queda: (n) => `Vi que as vendas da ${n} no iFood caíram nesta semana e queria entender com você o que mudou.`,
  cancelamento: (n) => `Vi que os cancelamentos da ${n} no iFood subiram nesta semana e queria entender o motivo.`,
  nota: (n) => `Vi que a nota da ${n} no iFood caiu nesta semana e queria combinar com você como melhorar.`,
  pdv_desconectado: (n) => `O sistema de pedidos da ${n} parou de responder ao iFood e a loja não está recebendo pedidos.`,
  penalidade: (n) => `A ${n} aparece suspensa no iFood e quero te ajudar a resolver.`,
  repasse_bloqueado: (n) => `A ${n} está com o repasse bloqueado no iFood por uma pendência financeira.`,
  pausa: (n) => `Vi que a ${n} está pausada no iFood. É intencional?`,
};

function linkWhats(l) {
  let num = (l.whatsapp || "").replace(/\D/g, "");
  if (!num) return "";
  if (num.length <= 11) num = "55" + num;
  const frase = (FRASE_WHATS[l.passos?.[0]?.tipo] || ((n) => `Queria falar com você sobre a ${n} no iFood.`))(l.nome);
  const msg = `Oi, ${primeiroNome(l.responsavel) || "tudo bem"}! Aqui é ${primeiroNome(estado.usuario.nome)}, da Locus. ${frase} Consegue falar agora?`;
  return `https://wa.me/${num}?text=${encodeURIComponent(msg)}`;
}

function passosHtml(passos) {
  return `<ul class="passos">${passos.map((p) => `<li><div class="motivo">${esc(p.motivo)}</div><div class="fazer"><b>O que fazer:</b> ${esc(p.fazer)}</div></li>`).join("")}</ul>`;
}

function atendimentoHtml(l) {
  const a = l.atendimento, n = l.ultima_nota;
  const nota = n && n.texto ? `<div class="nota-equipe">“${esc(n.texto)}” <span class="sec-txt">${esc(primeiroNome(n.por))}, ${haQuanto(n.em)}</span></div>` : "";
  if (a) return `<div class="atendimento"><span class="pill locus semponto">${ico("mao")} ${a.por_id === estado.usuario.id ? "Você está cuidando" : esc(primeiroNome(a.por)) + " está cuidando"} · ${haQuanto(a.em)}</span>${nota}</div>`;
  if (l.concluido && l.nivel !== "ok") return `<div class="atendimento"><span class="sec-txt">Último atendimento concluído por ${esc(primeiroNome(l.concluido.por))} ${haQuanto(l.concluido.em)}, mas a loja continua com pendência.</span>${nota}</div>`;
  return nota ? `<div class="atendimento">${nota}</div>` : "";
}

function acoesLoja(l, { abrir = true } = {}) {
  const w = linkWhats(l), b = [];
  if (podeEditar()) {
    if (!l.atendimento && l.nivel !== "ok") b.push(`<button data-acomp="assumiu">${ico("mao")} Assumir</button>`);
    if (l.atendimento) b.push(`<button data-acomp="concluiu">${ico("ok")} Concluir</button>`);
    b.push(`<button class="sec" data-acomp="nota">${ico("nota")} Anotar</button>`);
  }
  if (w) b.push(`<a class="botao sec" href="${esc(w)}" target="_blank" rel="noopener" title="Abre o WhatsApp com uma mensagem pronta. Você revisa antes de enviar.">${ico("whats")} WhatsApp</a>`);
  if (abrir) b.push(`<a class="botao sec" href="#/loja/${l.loja_id}">Abrir loja ${ico("seta")}</a>`);
  return `<div class="acoes-loja">${b.join("")}</div>`;
}

function cartaoLoja(l) {
  return `<article class="cartao-loja ${l.nivel}" data-cartao="${l.loja_id}">
    <header><div><span class="pill ${l.nivel}">${NIVEL[l.nivel]}</span> ${linkLoja(l.loja_id, l.nome)}
      <div class="sec-txt">${subLoja(l)} · ${esc(l.status_texto)}</div></div>
      <div class="num"><b>${brl(l.fat_7d)}</b><div class="sec-txt">vendidos em 7 dias</div></div></header>
    ${passosHtml(l.passos)}${atendimentoHtml(l)}${acoesLoja(l)}</article>`;
}

// Liga os botões Assumir / Anotar / Concluir de qualquer lista de lojas.
function ligarAcompanhamento(raiz, lojas) {
  const porId = new Map(lojas.map((l) => [String(l.loja_id), l]));
  $$("[data-acomp]", raiz).forEach((b) => b.addEventListener("click", () => {
    const l = porId.get(b.closest("[data-cartao]").dataset.cartao);
    acompanhar(l, b.dataset.acomp, b);
  }));
}

async function acompanhar(l, tipo, botao) {
  const enviar = async (texto = "") => {
    await api(`/api/lojas/${l.loja_id}/anotacoes`, { method: "POST", body: { tipo, texto } });
    toast({ assumiu: `Você assumiu a ${l.nome}. A equipe já vê que está com você.`, nota: "Anotação salva no histórico da loja.", concluiu: `Atendimento da ${l.nome} concluído.` }[tipo]);
    atualizarContadores();
    render({ manter: true });
  };
  if (tipo === "assumiu") {
    botao.disabled = true;
    try { await enviar(); } catch (e) { botao.disabled = false; toast(e.message, true); }
    return;
  }
  const concluir = tipo === "concluiu";
  modal(`<h2>${concluir ? "Concluir atendimento" : "Anotar"} · ${esc(l.nome)}</h2>
    <label>${concluir ? "O que foi feito? (opcional)" : "O que aconteceu ou o que ficou combinado?"}<textarea id="acomp-texto" maxlength="1000" placeholder="${concluir ? "Ex.: dono religou o sistema, loja voltou a receber pedidos" : "Ex.: falei com a Ana, ela repõe o estoque amanhã"}"></textarea></label>
    <p class="nota">${concluir ? "Se a loja continuar com pendência, ela volta para a lista A fazer." : "Fica no histórico da loja, visível para quem acompanha esta carteira."}</p>
    <div class="acoes"><button class="sec" data-fechar>Cancelar</button><button id="acomp-salvar">${concluir ? "Concluir" : "Salvar anotação"}</button></div>`);
  $("#acomp-texto").focus();
  $("#acomp-salvar").addEventListener("click", async (e) => {
    const texto = $("#acomp-texto").value.trim();
    if (!concluir && !texto) return toast("Escreva a anotação antes de salvar.", true);
    e.currentTarget.disabled = true;
    try { await enviar(texto); fecharModal(); } catch (err) { e.currentTarget.disabled = false; toast(err.message, true); }
  });
}

// ---------- avisos: texto legível a partir do tipo ----------
const ROT_AVISO = { preco: "Preço alterado", status: "Item pausado ou reativado", nome: "Nome alterado", descricao: "Descrição alterada", item_novo: "Item novo", item_removido: "Item removido", operacao: "Operação da loja", isca: "Produto isca esgotado" };
function textoAviso(a) {
  const depois = (a.titulo || "").split(": ").slice(1).join(": ");
  const titulo = ROT_AVISO[a.tipo] ? `${ROT_AVISO[a.tipo]}${depois ? ": " + depois : ""}` : a.titulo;
  const detalhe = (a.detalhe ?? a.texto ?? "").replace(/ -> /g, " → ").replace(/\ba venda\b/g, "à venda");
  return { titulo, detalhe };
}
const origemAviso = (a) => (a.origem === "LOCUS" ? `<span class="pill locus semponto">Feito pela Locus${a.autor || a.por ? " · " + esc(primeiroNome(a.autor || a.por)) : ""}</span>` : `<span class="pill neutro semponto">Feito fora do painel</span>`);

// ---------- telas ----------
const dataLonga = (iso) => new Date(iso + "T12:00:00").toLocaleDateString("pt-BR", { day: "numeric", month: "long", year: "numeric" });
const tituloNoticia = (n) => `${esc(n.titulo)} <em>${esc(n.destaque || "")}</em>`;
const cartaoNoticia = (n, cls = "") => `<a class="noticia ${cls}" href="#/noticias/${esc(n.slug)}">
    <span class="capa"><img src="${esc(n.capa)}" alt="" loading="lazy" width="1536" height="1024"></span>
    <span class="corpo"><span class="meta"><span class="pill locus semponto">${esc(n.categoria)}</span><span>${dataLonga(n.data)}</span></span>
      <b class="tit">${tituloNoticia(n)}</b><span class="res">${esc(n.resumo)}</span>
      <span class="ler">Ler matéria ${ico("seta")}</span></span></a>`;

const TELAS = {
  async inicio(el) {
    const [d, nots] = await Promise.all([api("/api/inicio"), api("/api/noticias").catch(() => ({ noticias: [] }))]);
    estado.naoLidos = d.avisos.nao_lidos;
    estado.aFazer = d.itens.filter((i) => !i.atendimento).length;
    menu();
    const u = estado.usuario, h = new Date().getHours();
    const fazer = d.itens.filter((i) => !i.atendimento), andamento = d.itens.filter((i) => i.atendimento);
    const meus = andamento.filter((i) => i.atendimento.por_id === u.id);
    const s = d.semana, a = s.atual, pend = d.conexao.pendente + d.conexao.convidada;
    const frase = !d.total_lojas ? "Você ainda não tem lojas na carteira. Peça a um administrador para vincular as suas."
      : !d.itens.length ? `Nenhuma das ${d.total_lojas} lojas precisa de você agora.`
      : `${plural(d.contagem.critico, "loja crítica", "lojas críticas")} e ${plural(d.contagem.atencao, "em atenção", "em atenção")} entre ${d.total_lojas}. ${andamento.length ? `${plural(andamento.length, "já está", "já estão")} em atendimento.` : "Nenhuma em atendimento ainda."}`;
    const MOSTRAR = 5;
    el.innerHTML = `<div class="cabeca"><div><h1 class="grande">${h < 12 ? "Bom dia" : h < 18 ? "Boa tarde" : "Boa noite"}, <em>${esc(primeiroNome(u.nome))}.</em></h1>
        <p class="sub">${esc(frase)}</p></div>${d.total_lojas ? semaforo(d.contagem, true) : ""}</div>
      ${u.papel === "leitura" ? `<div class="alerta info" style="margin-bottom:14px"><span>Você acompanha a carteira de <b>${esc(u.carteira_de || "um gestor")}</b>. Seu acesso é de leitura: dá para ver tudo, sem alterar.</span></div>` : ""}
      <section><div class="titulo-secao"><h2>Por onde começar</h2>${fazer.length > MOSTRAR ? `<a href="#/fila">Ver as ${fazer.length} da fila ${ico("seta")}</a>` : ""}</div>
        ${fazer.length ? `<div class="lista-cartoes">${fazer.slice(0, MOSTRAR).map(cartaoLoja).join("")}</div>`
          : `<div class="cartao">${vazio(d.itens.length ? "Tudo que estava pendente já tem alguém cuidando" : "Tudo certo por aqui", d.itens.length ? "Acompanhe abaixo o que está em andamento." : "Nenhuma loja com queda fora do normal, cancelamento alto, nota baixa ou problema de operação.")}</div>`}
      </section>
      ${andamento.length ? `<section class="mt2"><div class="titulo-secao"><h2>Em andamento${meus.length && meus.length !== andamento.length ? ` · ${meus.length} com você` : ""}</h2><a href="#/fila?aba=andamento">Ver todas ${ico("seta")}</a></div>
        <div class="cartao lista-simples">${andamento.slice(0, 6).map((i) => `<a href="#/loja/${i.loja_id}"><span class="ponto-nivel ${i.nivel}"></span><span><b>${esc(i.nome)}</b><span class="sec-txt"> · ${i.atendimento.por_id === u.id ? "com você" : "com " + esc(primeiroNome(i.atendimento.por))} ${haQuanto(i.atendimento.em)}</span>${i.ultima_nota?.texto ? `<div class="sec-txt">“${esc(i.ultima_nota.texto)}”</div>` : ""}</span>${ico("seta")}</a>`).join("")}</div></section>` : ""}
      <div class="grade g3 mt2">
        <a class="cartao atalho" href="#/dashboard"><div class="rotulo">${esc(nomeCarteira())} · últimos 7 dias</div><div class="valor">${brl(a.faturamento)}</div>${variacao(s.variacao.faturamento, { sufixo: " vs 7 dias antes" })}
          <div class="sec-txt">${int(a.pedidos)} pedidos · cancelamento ${pct(a.cancelamento)}${a.nota ? ` · nota ${a.nota.toLocaleString("pt-BR", { minimumFractionDigits: 1 })}` : ""}</div></a>
        <a class="cartao atalho" href="#/avisos${d.avisos.nao_lidos ? "?f=nao_lidos" : ""}"><div class="rotulo">Mudanças que você ainda não viu</div><div class="valor">${int(d.avisos.nao_lidos)}</div>
          ${d.avisos.recentes.length ? d.avisos.recentes.slice(0, 2).map((x) => `<div class="sec-txt corta">${esc(textoAviso(x).titulo)} · ${esc(x.loja)}</div>`).join("") : '<div class="sec-txt">Nada novo no cardápio ou na operação das lojas.</div>'}</a>
        <a class="cartao atalho" href="#/onboarding"><div class="rotulo">Lojas ainda não conectadas ao iFood</div><div class="valor">${int(pend)}</div>
          <div class="sec-txt">${pend ? `${d.conexao.pendente} sem convite · ${d.conexao.convidada} aguardando o lojista aprovar` : "Todas as lojas já autorizaram a Locus."}</div></a>
      </div>
      ${d.por_gestor.length ? `<section class="mt2"><div class="titulo-secao"><h2>Como está cada gestor</h2><a href="#/panorama">Comparar resultados ${ico("seta")}</a></div>
        <div class="cartao"><div class="tabela"><table class="empilha"><thead><tr><th>Gestor</th><th class="num">Lojas</th><th class="num">Críticas</th><th class="num">Em atenção</th><th class="num">Em atendimento</th></tr></thead><tbody>
        ${d.por_gestor.map((g) => `<tr class="clicavel" data-gestor="${esc(g.gestor)}"><td data-rot="Gestor"><b>${esc(g.gestor)}</b></td><td class="num" data-rot="Lojas">${g.lojas}</td><td class="num" data-rot="Críticas">${g.critico ? `<span class="pill critico semponto">${g.critico}</span>` : "0"}</td><td class="num" data-rot="Em atenção">${g.atencao ? `<span class="pill atencao semponto">${g.atencao}</span>` : "0"}</td><td class="num" data-rot="Em atendimento">${g.em_atendimento} de ${g.critico + g.atencao}</td></tr>`).join("")}
        </tbody></table></div><p class="nota">Clique num gestor para ver a fila dele.</p></div></section>` : ""}
      ${nots.noticias.length ? `<section class="mt2"><div class="titulo-secao"><h2>Notícias do Hub</h2><a href="#/noticias">Ver todas ${ico("seta")}</a></div>
        <div class="grade g-noticias">${nots.noticias.slice(0, 3).map((n) => cartaoNoticia(n)).join("")}</div></section>` : ""}
      <p class="nota mt2">Números do iFood até ${dataBr(d.dados_ate).replace(/\.$/, "")}. O dia de hoje entra amanhã.</p>`;
    ligarAcompanhamento(el, d.itens);
    $$("[data-gestor]", el).forEach((tr) => tr.addEventListener("click", () => (location.hash = `#/fila?gestor=${encodeURIComponent(tr.dataset.gestor)}`)));
    boasVindas();
  },

  async panorama(el) {
    const d = await api(`/api/panorama?dias=${estado.dias}`);
    el.innerHTML = `<div class="cabeca"><div><h1>Visão da empresa</h1><p class="sub">${d.total_lojas} lojas · ${dataBr(d.resumo.periodo.de)} a ${dataBr(d.resumo.periodo.ate)}, comparado aos ${d.resumo.periodo.dias} dias anteriores</p></div>${semaforo(d.semaforo, true)}</div>
      ${kpis(d.resumo)}
      <div class="cartao mt">${tituloGrafico(estado.dias)}${grafico(d.serie, estado.dias)}</div>
      <div class="cartao mt"><div class="topo-cartao"><h2>Resultado por gestor</h2><span class="nota">Clique num gestor para ver a fila dele</span></div><div class="tabela"><table class="empilha"><thead><tr><th>Gestor</th><th class="num">Lojas</th><th class="num">Faturamento</th><th class="num">Variação</th><th class="num">Ticket médio</th><th class="num">Cancelamento</th><th>Situação das lojas</th></tr></thead><tbody>
        ${d.por_gestor.map((g) => `<tr class="clicavel" data-gestor="${esc(g.gestor)}"><td data-rot="Gestor"><strong>${esc(g.gestor)}</strong></td><td class="num" data-rot="Lojas">${g.lojas}</td><td class="num" data-rot="Faturamento">${brl(g.atual.faturamento)}</td><td class="num" data-rot="Variação">${variacao(g.variacao.faturamento)}</td><td class="num" data-rot="Ticket médio">${brl(g.atual.ticket)}</td><td class="num" data-rot="Cancelamento">${pct(g.atual.cancelamento)}</td><td data-rot="Situação">${semaforo(g.semaforo)}</td></tr>`).join("")}
      </tbody></table></div></div>
      <div class="grade g2 mt">
        <div class="cartao"><h2>Quem mais vendeu</h2><div id="t-top"></div></div>
        <div class="cartao"><h2>Quem mais caiu</h2><div id="t-quedas"></div></div>
      </div>`;
    const cols = COLS_RANKING().map((c) => ({ ...c, ordem: false }));
    $("#t-top", el).innerHTML = tabela("top", cols, d.ranking.slice(0, 10), { ordem: "-" });
    $("#t-quedas", el).innerHTML = tabela("quedas", cols, [...d.ranking].filter((r) => r.variacao != null).sort((a, b) => a.variacao - b.variacao).slice(0, 10), { ordem: "-" });
    ligarLinhasLoja(el);
    $$("[data-gestor]", el).forEach((tr) => tr.addEventListener("click", () => (location.hash = `#/fila?gestor=${encodeURIComponent(tr.dataset.gestor)}`)));
    ligarGraficos(el);
  },

  async dashboard(el) {
    const d = await api(`/api/dashboard?dias=${estado.dias}`);
    if (!d.total_lojas) { el.innerHTML = `<h1>${nomeCarteira()}</h1><div class="cartao mt">${vazio("Nenhuma loja na sua carteira ainda", "Peça a um administrador da Locus para vincular as suas lojas.")}</div>`; return; }
    el.innerHTML = `<div class="cabeca"><div><h1>${nomeCarteira()}</h1><p class="sub">${d.total_lojas} lojas · ${dataBr(d.resumo.periodo.de)} a ${dataBr(d.resumo.periodo.ate)}, comparado aos ${d.resumo.periodo.dias} dias anteriores</p></div>${semaforo(d.semaforo, true)}</div>
      ${kpis(d.resumo)}
      <div class="cartao mt">${tituloGrafico(estado.dias)}${grafico(d.serie, estado.dias)}</div>
      <div class="cartao mt"><div class="topo-cartao"><h2>Lojas</h2><div class="filtros">${busca("carteira", ehAdmin() ? "Filtrar por loja, estado ou gestor" : "Filtrar por loja")}</div></div><div id="carteira"></div><p class="nota">Clique no título de uma coluna para ordenar e numa loja para abrir.</p></div>`;
    blocoTabela(el, "carteira", () => tabela("carteira", COLS_RANKING(), d.ranking, { busca: (l) => `${l.nome} ${l.uf} ${l.gestor || ""}`, ordem: "faturamento" }));
    ligarGraficos(el);
  },

  async fila(el) {
    const q = query();
    const nivel = ["critico", "atencao"].includes(q.get("nivel")) ? q.get("nivel") : "";
    const aba = q.get("nivel") === "ok" ? "ok" : ["andamento", "ok"].includes(q.get("aba")) ? q.get("aba") : "fazer";
    const gestor = q.get("gestor") || "";
    const d = await api("/api/fila");
    const base = gestor ? d.itens.filter((f) => (f.gestor || "Sem gestor") === gestor) : d.itens;
    const grupos = { fazer: base.filter((f) => f.nivel !== "ok" && !f.atendimento), andamento: base.filter((f) => f.nivel !== "ok" && f.atendimento), ok: base.filter((f) => f.nivel === "ok") };
    const gestores = [...new Set(d.itens.map((f) => f.gestor || "Sem gestor"))].sort();
    const ir = (mud) => {
      const p = { aba, nivel, gestor, ...mud };
      const s = new URLSearchParams(Object.entries(p).filter(([k, v]) => v && !(k === "aba" && v === "fazer")));
      location.hash = "#/fila" + (String(s) ? "?" + s : "");
    };
    const ABAS = [["fazer", "A fazer"], ["andamento", "Em andamento"], ["ok", "Tudo certo"]];
    el.innerHTML = `<div class="cabeca"><div><h1>Fila de trabalho</h1><p class="sub">As lojas que precisam de alguém, da mais urgente para a menos, com o motivo e o que fazer. Assuma uma loja para a equipe saber que ela está com você.</p></div></div>
      <div class="abas" role="tablist">${ABAS.map(([k, t]) => `<button role="tab" aria-selected="${k === aba}" class="${k === aba ? "ativo" : ""}" data-aba="${k}">${t} <span class="contador ${k === "fazer" && grupos.fazer.length ? "critico" : ""}">${grupos[k].length}</span></button>`).join("")}</div>
      <div class="filtros barra-filtros">
        ${aba !== "ok" ? [["", "Todas"], ["critico", "Só críticas"], ["atencao", "Só em atenção"]].map(([k, t]) => `<button class="sec ${k === nivel ? "ativo" : ""}" data-nivel="${k}">${t}</button>`).join("") : ""}
        ${ehAdmin() ? `<select id="f-gestor" aria-label="Gestor"><option value="">Todos os gestores</option>${gestores.map((g) => `<option ${g === gestor ? "selected" : ""}>${esc(g)}</option>`).join("")}</select>` : ""}
        <input type="search" id="f-fila" placeholder="Buscar loja ou cidade" aria-label="Buscar loja ou cidade" value="${esc(TELAS.fila._busca || "")}">
      </div><div id="fila"></div>`;
    $$("[data-aba]", el).forEach((b) => b.addEventListener("click", () => ir({ aba: b.dataset.aba, nivel: b.dataset.aba === "ok" ? "" : nivel })));
    $$("[data-nivel]", el).forEach((b) => b.addEventListener("click", () => ir({ nivel: b.dataset.nivel })));
    $("#f-gestor", el)?.addEventListener("change", (e) => ir({ gestor: e.target.value }));
    const caixa = $("#fila", el);
    const desenhar = () => {
      const f = (TELAS.fila._busca || "").trim().toLowerCase();
      let ls = grupos[aba].filter((x) => (!nivel || aba === "ok" || x.nivel === nivel) && (!f || `${x.nome} ${x.cidade} ${x.gestor || ""}`.toLowerCase().includes(f)));
      if (!ls.length) {
        const msg = { fazer: ["Nada a fazer por aqui", grupos.andamento.length ? "As lojas com pendência já estão em atendimento." : "Nenhuma loja com pendência. Bom sinal."], andamento: ["Nenhuma loja em atendimento", "Quando alguém clicar em Assumir numa loja, ela aparece aqui."], ok: ["Nenhuma loja encontrada", ""] }[aba];
        caixa.innerHTML = `<div class="cartao">${vazio(f || nivel ? "Nenhuma loja com esse filtro" : msg[0], f || nivel ? "" : msg[1])}</div>`;
        return;
      }
      if (aba === "ok") {
        caixa.innerHTML = `<div class="cartao">${tabela("fila-ok", [
          { titulo: "Loja", campo: "nome", html: (x) => `${linkLoja(x.loja_id, x.nome)}<div class="sec-txt">${subLoja(x)}</div>` },
          { titulo: "Agora", campo: "status_texto", html: (x) => `<span class="pill neutro semponto">${esc(x.status_texto)}</span>` },
          { titulo: "Vendas em 7 dias", campo: "fat_7d", num: true, html: (x) => brl(x.fat_7d) },
          { titulo: "Média semanal", campo: "media_semanal", num: true, html: (x) => brl(x.media_semanal) },
        ], ls, { ordem: "fat_7d" })}<p class="nota">Loja fechada fora do horário dela não é problema, por isso aparece aqui.</p></div>`;
        ligarTabela(caixa, "fila-ok", desenhar);
        return;
      }
      caixa.innerHTML = `<div class="lista-cartoes">${ls.map(cartaoLoja).join("")}</div>`;
      ligarAcompanhamento(caixa, ls);
    };
    desenhar();
    $("#f-fila", el).addEventListener("input", (e) => { TELAS.fila._busca = e.target.value; desenhar(); });
  },

  async loja(el, id) {
    if (!id) { location.hash = "#/dashboard"; return; }
    const l = await api(`/api/lojas/${id}?dias=${estado.dias}`);
    l.loja_id = l.id; l.nivel = l.semaforo.nivel;
    definirMigalha([nomeCarteira(), l.nome], "#/dashboard");
    const conectada = l.status_conexao === "conectada";
    const editavel = podeEditar() && conectada;
    const ok = l.nivel === "ok";
    el.innerHTML = `<div data-cartao="${l.id}">
      <div class="cabeca loja-cabeca"><div>
        <h1>${esc(l.nome)}</h1><div class="meta"><span class="pill ${l.nivel}">${NIVEL[l.nivel]}</span><span class="pill neutro semponto">${esc(l.status_texto)}</span><span class="sec-txt">${esc(l.segmento)} · ${esc(l.cidade)}/${esc(l.uf)}${l.gestor && estado.usuario.papel !== "gestor" ? " · gestor: " + esc(l.gestor) : ""}</span></div></div>
        <div class="filtros"><a class="botao sec" href="#/vendas/${l.id}">${ico("vendas")} Vendas no iFood</a><a class="botao sec" href="#/cardapio/${l.id}">${ico("cardapio")} Cardápio</a>
        ${editavel ? `<button class="sec" id="btn-sync" title="Busca agora no iFood o cardápio e a situação desta loja">${ico("sync")} Atualizar do iFood</button>` : ""}</div></div>
      <div class="alerta ${l.nivel}"><strong>${ok ? "Tudo certo com esta loja" : l.passos.length > 1 ? `Esta loja precisa de atenção por ${l.passos.length} motivos` : "Por que esta loja precisa de atenção"}</strong>
        ${ok ? '<span class="sec-txt">Vendas dentro do normal dela, cancelamento e nota no esperado, sem problema de operação.</span>' : passosHtml(l.passos)}
        ${atendimentoHtml(l)}${acoesLoja(l, { abrir: false })}</div>
      ${!conectada ? `<div class="alerta atencao mt"><strong>Esta loja ainda não autorizou a Locus no iFood</strong><span>Sem a autorização não dá para ver nem editar o cardápio dela. <a href="#/onboarding">Gerar o código e enviar ao responsável</a>.</span></div>` : ""}
      </div>
      <div class="mt">${kpis(l.resumo)}</div>
      <div class="grade g-loja mt">
        <div class="cartao">${tituloGrafico(estado.dias)}${grafico(l.serie, estado.dias)}
          <p class="nota">Últimos 7 dias: <b>${brl(l.fat_7d)}</b>. Média semanal das 12 semanas anteriores: <b>${brl(l.media_semanal)}</b>. ${dica("A loja só é marcada como queda quando vende bem menos que o normal DELA: pelo menos 8% abaixo da própria média e fora da oscilação de sempre. Assim uma loja que varia muito não vive em alerta.")}</p></div>
        <div class="cartao"><h2>Dados da loja</h2><dl class="dl">
          <dt>Responsável</dt><dd>${esc(l.responsavel || "–")}</dd>
          <dt>WhatsApp</dt><dd>${esc(l.whatsapp || "–")}</dd>
          <dt>Horário</dt><dd>${esc(l.horario.abre)} às ${esc(l.horario.fecha)}</dd>
          <dt>Gestor</dt><dd id="dd-gestor">${esc(l.gestor || "Sem gestor")}${ehAdmin() ? ' <button class="link" id="trocar-gestor">Trocar</button>' : ""}</dd>
          <dt>iFood</dt><dd>${esc(CONEXAO[l.status_conexao] || l.status_conexao)}</dd>
          <dt>Atualizada em</dt><dd>${l.sincronizada_em ? dataHora(l.sincronizada_em) : "Ainda não sincronizada"}</dd>
          <dt>Código iFood ${dica("Identificador da loja no iFood (merchant ID). Útil ao abrir chamado no suporte.")}</dt><dd class="sec-txt quebra">${esc(l.merchant_id)}</dd></dl></div>
      </div>
      ${conectada ? `<div class="cartao mt" id="operacao"><div class="topo-cartao"><h2>Operação no iFood</h2><span class="nota">Pausas e horários de funcionamento, direto no iFood</span></div><div class="esqueleto" style="height:80px"></div></div>` : ""}
      <div class="cartao mt"><div class="topo-cartao"><h2>Histórico da loja</h2><span class="nota">O que a equipe anotou e o que mudou no cardápio e na operação</span></div><div id="historico"><div class="esqueleto" style="height:80px"></div></div></div>`;
    ligarGraficos(el);
    ligarAcompanhamento(el, [l]);
    $("#btn-sync", el)?.addEventListener("click", async (e) => {
      const b = e.currentTarget;
      b.disabled = true;
      try { const r = await api(`/api/lojas/${l.id}/sync`, { method: "POST" }); toast(r.avisos_gerados ? `Atualizado. ${plural(r.avisos_gerados, "mudança nova encontrada", "mudanças novas encontradas")}.` : "Atualizado. Nenhuma mudança nova no iFood."); atualizarContadores(); render({ manter: true }); }
      catch (err) { toast(err.message, true); b.disabled = false; }
    });
    $("#trocar-gestor", el)?.addEventListener("click", async () => {
      const us = (await api("/api/usuarios")).filter((x) => x.papel === "gestor" && x.ativo);
      modal(`<h2>Trocar o gestor · ${esc(l.nome)}</h2><label>Gestor responsável<select id="novo-gestor"><option value="">Sem gestor</option>${us.map((g) => `<option value="${g.id}" ${g.id === l.gestor_id ? "selected" : ""}>${esc(g.nome)} · ${g.lojas} lojas</option>`).join("")}</select></label>
        <p class="nota">A loja sai da carteira atual e passa a aparecer só para o novo gestor.</p><div class="acoes"><button class="sec" data-fechar>Cancelar</button><button id="salvar-gestor">Salvar</button></div>`);
      $("#salvar-gestor").addEventListener("click", async () => {
        try { await api(`/api/lojas/${l.id}/gestor`, { method: "PATCH", body: { gestor_id: Number($("#novo-gestor").value) || null } }); fecharModal(); toast("Gestor atualizado."); estado.lojas = null; render({ manter: true }); }
        catch (e) { toast(e.message, true); }
      });
    });
    if (conectada) carregarOperacao(l, editavel);
    api(`/api/lojas/${l.id}/historico`, { semCache: true }).then((h) => {
      const caixa = $("#historico", el);
      if (!caixa) return;
      const ROT = { assumiu: "assumiu a loja", nota: "anotou", concluiu: "concluiu o atendimento" };
      caixa.innerHTML = h.length ? `<ul class="linha-tempo">${h.map((e) => {
        if (e.classe === "equipe") return `<li class="equipe"><div><b>${esc(e.por)}</b> ${ROT[e.tipo] || e.tipo}${e.texto ? `<div class="nota-equipe">“${esc(e.texto)}”</div>` : ""}</div><time title="${dataHora(e.em)}">${haQuanto(e.em)}</time></li>`;
        const t = textoAviso(e);
        return `<li><div>${esc(t.titulo)}${t.detalhe ? `<div class="sec-txt">${esc(t.detalhe)}</div>` : ""}<div style="margin-top:4px">${origemAviso(e)}</div></div><time title="${dataHora(e.em)}">${haQuanto(e.em)}</time></li>`;
      }).join("")}</ul>` : vazio("Nada registrado ainda", podeEditar() ? "Use Anotar para registrar o que foi combinado com a loja." : "");
    }).catch(() => { const c = $("#historico", el); if (c) c.innerHTML = vazio("Não foi possível carregar o histórico"); });
  },

  async cardapio(el, lojaId) {
    const lojas = await carregarLojas();
    const conectadas = lojas.filter((l) => l.status_conexao === "conectada");
    const ultima = localStorage.getItem("lh_cardapio");
    lojaId = lojaId || (lojas.some((l) => String(l.id) === ultima) ? ultima : conectadas[0]?.id);
    if (!lojaId) { el.innerHTML = `<h1>Cardápio</h1><div class="cartao mt">${vazio("Nenhuma loja na sua carteira")}</div>`; return; }
    localStorage.setItem("lh_cardapio", lojaId);
    const op = (l) => `<option value="${l.id}" ${String(l.id) === String(lojaId) ? "selected" : ""}>${esc(l.nome)} · ${esc(l.cidade)}</option>`;
    const fora = lojas.filter((l) => l.status_conexao !== "conectada");
    const opcoes = `<optgroup label="Conectadas ao iFood">${conectadas.map(op).join("")}</optgroup>${fora.length ? `<optgroup label="Ainda não conectadas">${fora.map(op).join("")}</optgroup>` : ""}`;
    const [loja, cat] = await Promise.all([api(`/api/lojas/${lojaId}?dias=${estado.dias}`), api(`/api/lojas/${lojaId}/cardapio`)]);
    definirMigalha(["Cardápio", loja.nome], "#/cardapio");
    const conectada = loja.status_conexao === "conectada";
    const editavel = podeEditar() && conectada;
    el.innerHTML = `<div class="cabeca"><div><h1>Cardápio</h1><p class="sub">${linkLoja(loja.id, loja.nome)} · ${cat.total_itens} itens${cat.pausados ? ` · ${cat.pausados} pausados` : ""}</p></div>
        <div class="filtros"><select id="sel-loja" aria-label="Trocar de loja">${opcoes}</select>${editavel ? `<button id="btn-novo-item">+ Novo item</button><button class="sec" id="btn-nova-cat">+ Categoria</button><button class="sec" id="btn-sync" title="Busca agora o cardápio no iFood">${ico("sync")} Atualizar do iFood</button>` : ""}</div></div>
      ${estado.leituraIfood && estado.leituraIfood.loja === loja.id ? `<div class="alerta ok" id="leitura-ifood" style="margin-bottom:14px"><strong>Cardápio lido agora do iFood às ${estado.leituraIfood.hora}</strong><span>${plural(cat.total_itens, "item", "itens")} em ${plural(cat.categorias.length, "categoria", "categorias")}, do jeito que estão no iFood.${estado.leituraIfood.mudancas ? ` ${plural(estado.leituraIfood.mudancas, "mudança nova encontrada", "mudanças novas encontradas")}.` : ""}</span></div>` : ""}
      ${!conectada ? `<div class="alerta atencao" style="margin-bottom:14px"><strong>Esta loja ainda não autorizou a Locus no iFood</strong><span>Por isso o cardápio não aparece. <a href="#/onboarding">Gerar o código e enviar ao responsável</a>.</span></div>` : ""}
      ${cat.total_itens ? `<div class="filtros barra-filtros"><input type="search" id="filtro-item" placeholder="Buscar item" aria-label="Buscar item">
        <button class="sec" id="so-pausados" aria-pressed="false">Só pausados${cat.pausados ? ` · ${cat.pausados}` : ""}</button>
        ${editavel ? '<span class="nota">Mude o preço direto no campo. Clique no nome para editar o texto. Marque vários itens para pausar ou reajustar de uma vez.</span>' : podeEditar() ? "" : '<span class="nota">Seu acesso é de leitura: você vê o cardápio, sem alterar.</span>'}</div>` : ""}
      <div class="cartao" id="lista">${cat.categorias.map((c) => `<div class="cat"><h2>${esc(c.nome)} <span class="nota">${c.itens.length} itens</span>${editavel ? `<button class="link" data-sel-cat>Selecionar todos</button>` : ""}</h2>${c.itens.map((i) => linhaItem(i, editavel)).join("")}</div>`).join("") || vazio(conectada ? "Cardápio vazio" : "Sem cardápio para mostrar", conectada ? "Clique em Atualizar do iFood para buscar os itens." : "")}<div id="sem-item" class="hidden">${vazio("Nenhum item com esse filtro")}</div></div>
      ${editavel ? `<div class="barra-lote hidden" id="lote"><strong id="lote-n"></strong>
        <button data-lote="UNAVAILABLE">Pausar</button><button class="sec" data-lote="AVAILABLE">Reativar</button>
        <span class="sep"></span><label class="nota" for="lote-pct">Reajustar preço em</label><input id="lote-pct" type="number" step="0.5" style="width:84px" placeholder="ex.: 5" aria-label="Percentual de reajuste"><span class="nota">%</span><button class="sec" id="lote-aplicar-preco">Aplicar</button>
        <button class="link" id="lote-limpar">Limpar seleção</button></div>` : ""}
      ${conectada ? '<p class="nota">Toda alteração é registrada com o seu nome antes de ir para o iFood. Se o iFood recusar, a tela volta ao valor anterior. Editar nome ou descrição preserva complementos e preços por canal.</p>' : ""}`;
    $("#sel-loja", el).addEventListener("change", (e) => (location.hash = `#/cardapio/${e.target.value}`));
    estado.itensCardapio = new Map(cat.categorias.flatMap((c) => c.itens.map((i) => [String(i.id), i])));
    estado.lojaCardapio = loja.id;
    $$("[data-fotos]", el).forEach((b) => b.addEventListener("click", () => fotoEComplementos(estado.itensCardapio.get(b.closest("[data-item]").dataset.item))));
    $("#btn-nova-cat", el)?.addEventListener("click", () => novaCategoria(loja.id));
    $("#btn-novo-item", el)?.addEventListener("click", () => novoItem(loja.id, cat.categorias));
    $$("[data-canais]", el).forEach((b) => b.addEventListener("click", () => canaisItem(estado.itensCardapio.get(b.closest("[data-item]").dataset.item))));
    let soPausados = false;
    const filtrar = () => {
      const f = ($("#filtro-item", el)?.value || "").trim().toLowerCase();
      $$("[data-item]", el).forEach((li) => li.classList.toggle("hidden", (!!f && !li.textContent.toLowerCase().includes(f)) || (soPausados && !li.classList.contains("pausado"))));
      $$(".cat", el).forEach((c) => c.classList.toggle("hidden", !$$("[data-item]:not(.hidden)", c).length));
      $("#sem-item", el)?.classList.toggle("hidden", !!$$("[data-item]:not(.hidden)", el).length || !cat.total_itens);
    };
    $("#filtro-item", el)?.addEventListener("input", filtrar);
    $("#so-pausados", el)?.addEventListener("click", (e) => { soPausados = !soPausados; e.currentTarget.classList.toggle("ativo", soPausados); e.currentTarget.setAttribute("aria-pressed", soPausados); filtrar(); });
    if (!editavel) return;
    $("#btn-sync", el).addEventListener("click", async (e) => {
      const b = e.currentTarget;
      b.disabled = true;
      try { const r = await api(`/api/lojas/${lojaId}/sync`, { method: "POST" }); estado.leituraIfood = { loja: Number(lojaId), hora: new Date().toLocaleTimeString("pt-BR"), mudancas: r.avisos_gerados }; toast(r.avisos_gerados ? `Atualizado. ${plural(r.avisos_gerados, "mudança nova encontrada", "mudanças novas encontradas")}.` : "Atualizado. Nenhuma mudança nova no iFood."); atualizarContadores(); render({ manter: true }); }
      catch (err) { toast(err.message, true); b.disabled = false; }
    });
    ligarItens(el);
  },

  async avisos(el) {
    const filtro = query().get("f") || "";
    const params = filtro === "nao_lidos" ? "?so_nao_lidos=true" : filtro ? `?origem=${filtro}` : "";
    const d = await api("/api/avisos" + params, { semCache: true });
    estado.naoLidos = d.nao_lidos; menu();
    let dia = "";
    el.innerHTML = `<div class="cabeca"><div><h1>Avisos</h1><p class="sub">Tudo o que mudou no cardápio e na operação das lojas. Quando a mudança foi feita fora do painel (no Portal do Parceiro, por exemplo), o iFood não informa quem fez.</p></div></div>
      <div class="filtros barra-filtros">${[["", "Todos"], ["nao_lidos", `Não lidos · ${d.nao_lidos}`], ["LOCUS", "Feitos pela Locus"], ["EXTERNO", "Feitos fora do painel"]].map(([v, t]) => `<button class="sec ${v === filtro ? "ativo" : ""}" data-f="${v}">${t}</button>`).join("")}
      ${d.nao_lidos ? '<button class="link" id="ler-todos" style="margin-left:auto">Marcar todos como lidos</button>' : ""}</div>
      <div class="cartao">${d.itens.length ? d.itens.map((a) => {
        const t = textoAviso(a), r = rotuloDia(a.criado_em), cab = r !== dia ? `<h3 class="dia">${esc(r)}</h3>` : "";
        dia = r;
        return `${cab}<div class="aviso ${a.lido ? "" : "nao-lido"}" data-id="${a.id}"><span class="bolinha" title="${a.lido ? "" : "Não lido"}"></span>
        <div><div class="titulo">${esc(t.titulo)}</div>${t.detalhe ? `<div class="sec-txt" style="font-size:13px">${esc(t.detalhe)}</div>` : ""}
        <div class="meta"><a href="#/loja/${a.loja_id}">${esc(a.loja)}</a><span title="${dataHora(a.criado_em)}">${comoData(a.criado_em).toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" })}</span>${origemAviso(a)}${a.tipo !== "operacao" ? `<a href="#/cardapio/${a.loja_id}">Ver cardápio</a>` : ""}</div></div>
        <div>${a.lido ? "" : '<button class="sec" data-lido>Marcar como lido</button>'}</div></div>`;
      }).join("") + (d.itens.length >= 100 ? '<p class="nota">Mostrando os 100 mais recentes. O histórico completo de cada loja fica na página dela.</p>' : "")
        : vazio(filtro === "nao_lidos" ? "Você está em dia" : "Nenhum aviso por aqui", filtro === "nao_lidos" ? "Não há mudanças novas desde a sua última leitura." : "As mudanças aparecem aqui depois de cada sincronização com o iFood.")}</div>`;
    $$("[data-f]", el).forEach((b) => b.addEventListener("click", () => (location.hash = "#/avisos" + (b.dataset.f ? `?f=${b.dataset.f}` : ""))));
    $$("[data-lido]", el).forEach((b) => b.addEventListener("click", async () => {
      const av = b.closest("[data-id]");
      try {
        await api(`/api/avisos/${av.dataset.id}/lido`, { method: "POST" });
        av.classList.remove("nao-lido");
        b.remove();
        atualizarContadores();
      } catch (e) { toast(e.message, true); }
    }));
    $("#ler-todos", el)?.addEventListener("click", async () => {
      try { const r = await api("/api/avisos/lidos", { method: "POST", body: {} }); toast(`${plural(r.marcados, "aviso marcado", "avisos marcados")} como lido.`); atualizarContadores(); render(); }
      catch (e) { toast(e.message, true); }
    });
  },

  async onboarding(el) {
    const d = await api("/api/onboarding", { semCache: true });
    const cls = { pendente: "critico", convidada: "atencao", conectada: "ok" };
    const total = d.lojas.length || 1;
    const EXPL = { pendente: "Ainda sem convite. Gere o código e envie.", convidada: "Código enviado. Falta o lojista aprovar.", conectada: "Já dá para ver e editar o cardápio." };
    el.innerHTML = `<div class="cabeca"><div><h1>Conexão com o iFood</h1><p class="sub">Para a Locus ver e editar o cardápio, cada lojista precisa autorizar no Portal do Parceiro. São três passos: você gera o código, envia pelo WhatsApp e o lojista aprova. A liberação leva até 10 minutos.</p></div></div>
      <div class="grade g3">${Object.keys(CONEXAO).map((k) => `<div class="cartao kpi"><div class="rotulo"><span class="pill ${cls[k]}">${CONEXAO[k]}</span></div><div class="valor">${d.contagem[k]}</div><span class="var">${pct(d.contagem[k] / total, 0)} das lojas</span><div class="sec-txt">${EXPL[k]}</div></div>`).join("")}</div>
      <div class="cartao mt"><div class="topo-cartao"><h2>Lojas</h2><div class="filtros">${busca("onb", "Filtrar lojas")}</div></div><div id="onb"></div></div>`;
    const cols = [
      { titulo: "Loja", campo: "nome", html: (l) => `${linkLoja(l.id, l.nome)}<div class="sec-txt">${subLoja(l)}</div>` },
      { titulo: "Responsável", campo: "responsavel", html: (l) => `${esc(l.responsavel)}<div class="sec-txt">${esc(l.whatsapp)}</div>` },
      { titulo: "Situação", campo: "status_conexao", valor: (l) => ({ pendente: 2, convidada: 1, conectada: 0 }[l.status_conexao]), html: (l) => `<span class="pill ${cls[l.status_conexao]}">${CONEXAO[l.status_conexao]}</span>` },
      { titulo: "Código", campo: "codigo_vinculo", html: (l) => (l.codigo_vinculo ? `${esc(l.codigo_vinculo)}<div class="sec-txt">gerado ${haQuanto(l.codigo_gerado_em)}</div>` : '<span class="sec-txt">–</span>') },
      { titulo: "", campo: "acao", ordem: false, html: (l) => (podeEditar() && l.status_conexao !== "conectada" ? `<button class="${l.codigo_vinculo ? "sec" : ""}" data-codigo="${l.id}">${l.codigo_vinculo ? "Enviar de novo" : "Gerar código"}</button>` : "") },
    ];
    const ligar = () => $$("[data-codigo]", el).forEach((b) => b.addEventListener("click", async (e) => {
      e.stopPropagation();
      b.disabled = true;
      try {
        const r = await api(`/api/onboarding/${b.dataset.codigo}/codigo`, { method: "POST" });
        modal(`<h2>Código ${esc(r.codigo)}</h2><p class="nota">Mensagem pronta para o responsável. Você pode ajustar o texto antes de enviar.</p><textarea id="msg">${esc(r.mensagem)}</textarea>
          <div class="acoes"><button class="sec" data-fechar>Fechar</button><button class="sec" id="copiar">Copiar</button>${r.whatsapp ? `<button id="abrir-whats">${ico("whats")} Abrir WhatsApp</button>` : ""}</div>`,
          () => render({ manter: true }));
        $("#copiar").addEventListener("click", async () => { try { await navigator.clipboard.writeText($("#msg").value); toast("Mensagem copiada."); } catch { $("#msg").select(); toast("Selecione o texto e copie manualmente.", true); } });
        $("#abrir-whats")?.addEventListener("click", () => window.open(`https://wa.me/${(r.whatsapp.length <= 11 ? "55" : "") + r.whatsapp}?text=${encodeURIComponent($("#msg").value)}`, "_blank", "noopener"));
      } catch (err) { toast(err.message, true); b.disabled = false; }
    }));
    const caixa = $("#onb", el);
    const desenhar = () => { caixa.innerHTML = tabela("onb", cols, d.lojas, { chave: "id", busca: (l) => `${l.nome} ${l.uf} ${l.gestor || ""} ${l.responsavel}`, ordem: "status_conexao", vazioTxt: "Nenhuma loja encontrada." }); ligarTabela(caixa, "onb", desenhar); ligar(); };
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
    el.innerHTML = `<div class="cabeca"><div><h1>Mapa das lojas</h1><p class="sub">Cada ponto é uma loja: a cor mostra a situação e o tamanho, o faturamento dos últimos ${d.dias} dias. Clique num ponto ou na lista para ver os números.</p></div>
        <div class="estados">${ufs.length > 1 ? ufs.map((u) => `<button class="sec" data-uf="${u}">${u} · ${d.lojas.filter((l) => l.uf === u).length}</button>`).join("") + '<button class="sec" data-uf="">Ver tudo</button>' : ""}</div></div>
      <div class="filtros barra-filtros">
        ${["critico", "atencao", "ok"].map((n) => `<button class="sec ativo" data-fnivel="${n}" aria-pressed="true"><span class="ponto-nivel ${n}" style="display:inline-block"></span> ${NIVEL[n]}</button>`).join("")}
        ${ehAdmin() ? `<select id="f-gestor" aria-label="Gestor"><option value="">Todos os gestores</option>${gestores.map((g) => `<option>${esc(g)}</option>`).join("")}</select>` : ""}
        <select id="f-seg" aria-label="Tipo de loja"><option value="">Todos os tipos de loja</option>${segmentos.map((g) => `<option>${esc(g)}</option>`).join("")}</select>
        <select id="f-metrica" aria-label="Tamanho do ponto"><option value="faturamento">Tamanho: faturamento</option><option value="pedidos">Tamanho: pedidos</option><option value="igual">Tamanho: igual</option></select>
        <span class="nota" id="contagem-mapa" style="margin-left:auto"></span></div>
      <div class="grade g-mapa"><div class="cartao" style="padding:8px"><div id="mapa-leaflet"></div></div>
        <div class="cartao" style="padding:10px"><input type="search" id="f-busca-mapa" placeholder="Buscar no mapa" aria-label="Buscar loja no mapa" style="margin-bottom:6px"><div class="lista-mapa" id="lista-mapa"></div></div></div>`;

    const L = window.L;
    const mapa = L.map($("#mapa-leaflet", el), { zoomControl: true, preferCanvas: true });
    L.tileLayer(`https://{s}.basemaps.cartocdn.com/${temaAtual() === "escuro" ? "dark_all" : "light_all"}/{z}/{x}/{y}{r}.png`, {
      maxZoom: 18, subdomains: "abcd",
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> &copy; <a href="https://carto.com/attributions">CARTO</a>',
    }).addTo(mapa);
    const maxFat = Math.max(...d.lojas.map((l) => l.faturamento), 1);
    const maxPed = Math.max(...d.lojas.map((l) => l.pedidos), 1);
    const raio = (l) => (metrica === "igual" ? 7 : 5 + 15 * Math.sqrt((metrica === "pedidos" ? l.pedidos / maxPed : l.faturamento / maxFat) || 0));
    const popup = (l) => `<h3>${esc(l.nome)}</h3><div class="nota">${esc(l.segmento)} · ${esc(l.cidade)}/${esc(l.uf)}${l.gestor && ehAdmin() ? " · " + esc(l.gestor) : ""}</div>
      <div style="margin-top:8px"><span class="pill ${l.nivel}">${NIVEL[l.nivel]}</span> <span class="pill neutro semponto">${esc(l.status_texto)}</span></div>
      <div class="nota" style="margin-top:6px;color:var(--suave)">${esc(l.motivo)}</div>
      <div class="numeros"><div><span class="nota">Faturamento em ${d.dias} dias</span><b>${brl(l.faturamento)}</b>${variacao(l.variacao)}</div><div><span class="nota">Pedidos</span><b>${int(l.pedidos)}</b></div>
        <div><span class="nota">Ticket médio</span><b>${brl(l.ticket)}</b></div><div><span class="nota">Nota · cancelamento (7 dias)</span><b>${l.nota_7d ? l.nota_7d.toLocaleString("pt-BR") + " ★" : "–"} · ${pct(l.cancelamento_7d)}</b></div></div>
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
      $("#lista-mapa", el).innerHTML = vs.sort((a, b) => ordem[a.nivel] - ordem[b.nivel] || b.faturamento - a.faturamento).map((l) => `<div class="linha ${l.loja_id === selecionada ? "sel" : ""}" data-id="${l.loja_id}" tabindex="0" role="button">
        <span class="ponto-nivel ${l.nivel}"></span><div><strong>${esc(l.nome)}</strong><div class="sec-txt">${esc(l.cidade)}/${esc(l.uf)} · ${esc(l.motivo)}</div></div><div class="num">${brlCurto(l.faturamento)}</div></div>`).join("") || vazio("Nenhuma loja com esses filtros");
      $$("#lista-mapa .linha", el).forEach((li) => {
        li.addEventListener("click", () => marcar(Number(li.dataset.id), true));
        li.addEventListener("keydown", (e) => { if (e.key === "Enter") marcar(Number(li.dataset.id), true); });
      });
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
      b.setAttribute("aria-pressed", fNivel.has(n));
      atualizar();
    }));
    $("#f-gestor", el)?.addEventListener("change", (e) => { fGestor = e.target.value; atualizar(true); });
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

  async pedidos(el) {
    const aba = query().get("aba") === "decididos" ? "decididos" : "pendente";
    const [d, num, grupos, lojas] = await Promise.all([
      api(`/api/pedidos?estado=${aba}`, { semCache: true }),
      api("/api/whatsapp/meu-numero", { semCache: true }),
      ehAdmin() ? api("/api/whatsapp/grupos", { semCache: true }) : Promise.resolve([]),
      podeEditar() ? (estado.lojas || carregarLojas()) : Promise.resolve([]),
    ]);
    estado.pedidos = d.pendentes;
    menu();
    const ESTADO = { pendente: ["atencao", "Esperando aprovação"], aplicada: ["ok", "Aplicado no iFood"], recusada: ["neutro", "Recusado"], erro: ["critico", "iFood recusou"], aplicando: ["atencao", "Aplicando"] };
    const semGrupo = grupos.filter((g) => !g.loja_id);
    const campo = (a, i) => a.tipo === "preco" ? `<input type="number" step="0.01" min="0.01" value="${a.depois}" data-valor="${i}" aria-label="Preço novo de ${esc(a.item)}" style="width:110px">`
      : a.tipo === "nome" ? `<input value="${esc(a.depois)}" data-valor="${i}" aria-label="Nome novo" maxlength="200">`
      : a.tipo === "limite" ? `<input type="number" step="1" min="1" max="99999" value="${a.depois}" data-valor="${i}" aria-label="Pausar ${esc(a.item)} depois de quantas vendas" style="width:96px">`
      : `<select data-valor="${i}" aria-label="O que fazer com ${esc(a.item)}"><option value="UNAVAILABLE" ${a.depois === "UNAVAILABLE" ? "selected" : ""}>Pausar</option><option value="AVAILABLE" ${a.depois === "AVAILABLE" ? "selected" : ""}>Reativar</option></select>`;
    const acoesHtml = (p) => {
      if (!p.acoes.length) return `<div class="alerta atencao"><span>${esc(p.duvida || "Não entendi o que mudar.")} Faça a mudança pelo <a href="#/cardapio/${p.loja_id}">cardápio</a> e recuse este pedido com uma explicação para o grupo.</span></div>`;
      if (p.estado !== "pendente" || !podeEditar()) return `<ul class="lista-acoes">${p.acoes.map((a) => `<li>${esc(a.descricao)}</li>`).join("")}</ul>`;
      return `<div class="lista-acoes edita">${p.acoes.map((a, i) => `<label class="linha-acao"><input type="checkbox" checked data-incluir="${i}" aria-label="Incluir">
        <span><b>${esc(a.item)}</b>${a.tipo === "preco" ? `<span class="sec-txt"> hoje ${brl(a.antes)}${a.depois / a.antes >= 1.3 || a.depois / a.antes <= 0.7 ? ' · <span style="color:var(--atencao)">mudança grande, confira</span>' : ""}</span>` : a.tipo === "nome" ? '<span class="sec-txt"> novo nome</span>' : a.tipo === "limite" ? '<span class="sec-txt"> pausar depois de quantas vendas</span>' : ""}</span>${campo(a, i)}</label>`).join("")}</div>`;
    };
    const conversa = (p) => p.mensagens.length ? `<details class="mt"><summary class="nota">O que o painel ${d.provider === "zapi" ? "enviou" : "enviaria"} no WhatsApp (${p.mensagens.length})</summary>${p.mensagens.map((m) => `<div class="msg-whats"><div class="nota">Para ${m.para === "grupo" ? "o grupo da loja" : esc(m.para)} · ${haQuanto(m.em)}${m.enviada === false ? " · não saiu" : ""}</div>${esc(m.texto).replace(/\n/g, "<br>")}</div>`).join("")}</details>` : "";
    const cartao = (p) => {
      const [cls, txt] = ESTADO[p.estado] || ["neutro", p.estado];
      return `<article class="cartao-loja ${p.estado === "pendente" ? "atencao" : p.estado === "erro" ? "critico" : ""}" data-pedido="${p.id}">
        <header><div><span class="nota">Pedido nº ${p.id} · ${haQuanto(p.criado_em)}</span><div>${linkLoja(p.loja_id, p.loja)}</div></div><span class="pill ${cls}">${txt}</span></header>
        <blockquote class="citacao"><b>${esc(p.autor)}</b> escreveu${p.pelo_grupo ? " no grupo" : ""}:<br>“${esc(p.texto)}”</blockquote>
        <div><div class="rotulo">${p.estado === "pendente" ? "O que vai mudar no iFood" : "Mudanças"}</div>${acoesHtml(p)}</div>
        ${p.estado !== "pendente" ? `<p class="sec-txt">${p.estado === "recusada" ? "Recusado" : "Aprovado"} por ${esc(p.decidido_por || "–")} ${haQuanto(p.decidido_em)}${p.motivo ? `: “${esc(p.motivo)}”` : ""}${p.resultado ? ` · ${esc(p.resultado)}` : ""}</p>` : ""}
        ${p.estado === "pendente" && podeEditar() ? `<div class="acoes">${p.acoes.length ? `<button data-aprovar="${p.id}">${ico("ok")} Aprovar e aplicar</button>` : ""}<button class="sec" data-recusar="${p.id}">Recusar</button></div>` : ""}
        ${conversa(p)}</article>`;
    };
    el.innerHTML = `<div class="cabeca"><div><h1>Pedidos do WhatsApp</h1><p class="sub">O que os lojistas pedem nos grupos (pausar, reativar, mudar preço ou nome). Nada muda no iFood antes de um gestor aprovar.</p></div></div>
      ${d.provider !== "zapi" ? `<div class="alerta info" style="margin-bottom:14px"><span><b>Modo de teste.</b> O WhatsApp da Locus ainda não está conectado: as mensagens não saem de verdade, aparecem dentro de cada pedido. Use “Testar uma mensagem” abaixo para ver como funciona.</span></div>` : ""}
      ${semGrupo.length ? `<div class="alerta atencao" style="margin-bottom:14px"><span>${plural(semGrupo.length, "grupo novo precisa", "grupos novos precisam")} ser ligado${semGrupo.length > 1 ? "s" : ""} a uma loja. Veja em Configurar, no fim da página.</span></div>` : ""}
      <div class="abas" role="tablist">${[["pendente", "Esperando aprovação", d.pendentes], ["decididos", "Já decididos"]].map(([k, t, n]) => `<button role="tab" aria-selected="${k === aba}" class="${k === aba ? "ativo" : ""}" data-aba="${k}">${t}${n != null ? ` <span class="contador ${n ? "atencao" : ""}">${n}</span>` : ""}</button>`).join("")}</div>
      <div class="lista-cartoes">${d.itens.map(cartao).join("") || `<div class="cartao">${vazio(aba === "pendente" ? "Nenhum pedido esperando você" : "Nenhum pedido decidido ainda", aba === "pendente" ? "Quando um lojista pedir uma mudança no grupo, ela aparece aqui e no seu WhatsApp." : "")}</div>`}</div>
      ${podeEditar() ? `<section class="mt2"><div class="titulo-secao"><h2>Testar uma mensagem</h2></div><form class="cartao grade" id="f-simular">
        <p class="nota">Escreva como o lojista escreveria no grupo. Exemplos: “pausa o açaí 500ml e a coca lata”, “aumenta o x-salada para 29,90”, “sobe 10% todos os açaí”, “pode voltar o x-bacon”.</p>
        <label>Loja<select name="loja_id" required><option value="">Escolha a loja</option>${lojas.map((l) => `<option value="${l.id}">${esc(l.nome)}</option>`).join("")}</select></label>
        <label>Mensagem do lojista<textarea name="texto" rows="2" required maxlength="2000" style="min-height:0"></textarea></label>
        <div class="acoes"><button>Enviar como lojista</button></div></form></section>
      <section class="mt2"><div class="titulo-secao"><h2>Configurar</h2></div><div class="cartao grade">
        <form id="f-numero" class="grade"><label>Seu WhatsApp, para receber os pedidos das suas lojas e aprovar respondendo SIM ou NÃO<input name="telefone" inputmode="tel" placeholder="(82) 99999-0000" value="${esc(num.telefone ? num.telefone.replace(/^55/, "") : "")}"></label>
          <div class="acoes"><button class="sec">Salvar número</button></div></form>
        ${ehAdmin() ? `<div><h3 style="margin:8px 0">Grupos de WhatsApp</h3><p class="nota">Cada grupo aparece aqui sozinho na primeira mensagem que chega nele. Escolha de qual loja ele é; até lá, as mensagens do grupo são ignoradas.</p>
          ${grupos.length ? `<div class="tabela"><table class="empilha"><thead><tr><th>Grupo</th><th>Loja</th></tr></thead><tbody>${grupos.map((g) => `<tr><td data-rot="Grupo"><b>${esc(g.nome)}</b></td><td data-rot="Loja"><select data-grupo="${g.id}" aria-label="Loja do grupo"><option value="">Nenhuma (ignorar)</option>${(estado.lojas || []).map((l) => `<option value="${l.id}" ${l.id === g.loja_id ? "selected" : ""}>${esc(l.nome)}</option>`).join("")}</select></td></tr>`).join("")}</tbody></table></div>` : '<p class="sec-txt">Nenhum grupo ainda. Eles aparecem depois que o WhatsApp da Locus for conectado.</p>'}</div>` : ""}
      </div></section>` : ""}`;

    $$("[data-aba]", el).forEach((b) => b.addEventListener("click", () => (location.hash = "#/pedidos" + (b.dataset.aba === "decididos" ? "?aba=decididos" : ""))));
    const pedido = (id) => d.itens.find((p) => p.id === Number(id));
    $$("[data-aprovar]", el).forEach((b) => b.addEventListener("click", async () => {
      const p = pedido(b.dataset.aprovar), art = b.closest("[data-pedido]");
      const acoes = p.acoes.map((a, i) => ({ a, i })).filter(({ i }) => $(`[data-incluir="${i}"]`, art)?.checked)
        .map(({ a, i }) => ({ tipo: a.tipo, item_id: a.item_id, depois: a.tipo === "preco" || a.tipo === "limite" ? Number($(`[data-valor="${i}"]`, art).value) : $(`[data-valor="${i}"]`, art).value.trim() }));
      if (!acoes.length) return toast("Marque pelo menos uma mudança, ou recuse o pedido.", true);
      if (acoes.some((a) => a.tipo === "preco" && !(a.depois > 0))) return toast("Confira os preços: algum está vazio ou zerado.", true);
      b.disabled = true;
      try {
        const r = await api(`/api/pedidos/${p.id}/aprovar`, { method: "POST", body: { acoes } });
        cache.clear();
        toast(r.estado === "aplicada" ? `Pedido nº ${p.id} aplicado no iFood. O grupo foi avisado.` : `O iFood recusou parte do pedido: ${r.resultado}`, r.estado !== "aplicada");
        render({ manter: true });
      } catch (e) { b.disabled = false; toast(e.message, true); }
    }));
    $$("[data-recusar]", el).forEach((b) => b.addEventListener("click", () => {
      const p = pedido(b.dataset.recusar);
      modal(`<h2>Recusar o pedido nº ${p.id}</h2><form id="f-recusa" class="grade"><p class="nota">A explicação vai para o grupo da ${esc(p.loja)}. Se deixar em branco, o grupo recebe “Seu gestor vai falar com você por aqui”.</p>
        <label>Explicação para o lojista (opcional)<textarea name="motivo" maxlength="500" style="min-height:90px" placeholder="Ex.: esse aumento deixa o item acima da concorrência; vamos conversar antes."></textarea></label>
        <div class="acoes"><button type="button" class="sec" data-fechar>Cancelar</button><button>Recusar</button></div></form>`);
      $("#f-recusa").addEventListener("submit", async (ev) => {
        ev.preventDefault();
        try { await api(`/api/pedidos/${p.id}/recusar`, { method: "POST", body: { motivo: ev.target.motivo.value.trim() } }); fecharModal(); cache.clear(); toast("Pedido recusado. O grupo foi avisado."); render({ manter: true }); }
        catch (e) { toast(e.message, true); }
      });
    }));
    $("#f-simular", el)?.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const f = ev.target;
      try {
        const r = await api("/api/pedidos/simular", { method: "POST", body: { loja_id: Number(f.loja_id.value), texto: f.texto.value.trim() } });
        if (!r.criado) return toast(r.mensagem, true);
        cache.clear();
        toast(`Pedido nº ${r.pedido.id} criado. Confira e aprove acima.`);
        if (aba !== "pendente") location.hash = "#/pedidos"; else render({ manter: true });
      } catch (e) { toast(e.message, true); }
    });
    $("#f-numero", el)?.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      try { const r = await api("/api/whatsapp/meu-numero", { method: "PUT", body: { telefone: ev.target.telefone.value } }); toast(r.telefone ? "Número salvo. Os pedidos das suas lojas vão chegar nele." : "Número removido."); }
      catch (e) { toast(e.message, true); }
    });
    $$("[data-grupo]", el).forEach((s) => s.addEventListener("change", async () => {
      try { await api(`/api/whatsapp/grupos/${s.dataset.grupo}`, { method: "PATCH", body: { loja_id: s.value ? Number(s.value) : null } }); toast("Grupo ligado à loja."); }
      catch (e) { toast(e.message, true); }
    }));
  },

  async campanhas(el) {
    const aba = query().get("aba") === "encerradas" ? "encerrada" : "ativa";
    const d = await api(`/api/campanhas?estado=${aba}`, { semCache: true });
    const ESTADO = { vendendo: ["ok", "Vendendo"], esgotado: ["atencao", "Esgotou · pausado"], erro: ["critico", "Com problema"], encerrado: ["neutro", "Limite retirado"] };
    const EXEMPLOS = ["na Açaí Centro, pausa o açaí 300ml quando vender 50", "campanha isca: Smash Prime, smash clássico 30 e fritas 20", "como está a campanha?", "encerra a campanha 3 e volta os itens"];
    const linhaItem = (c, ci) => {
      const [cls, txt] = ESTADO[ci.estado] || ["neutro", ci.estado];
      const pctV = Math.min(100, Math.round((ci.vendidas / ci.limite) * 100));
      return `<div class="isca">
        <div><b>${esc(ci.item)}</b><div class="sec-txt">${linkLoja(ci.loja_id, ci.loja)}</div></div>
        <div><div class="barra-isca" role="progressbar" aria-valuemin="0" aria-valuemax="${ci.limite}" aria-valuenow="${ci.vendidas}" aria-label="Vendidas de ${esc(ci.item)}"><i style="width:${ci.estado === "esgotado" ? 100 : pctV}%"></i></div>
          <div class="sec-txt">${ci.estado === "esgotado" ? `Vendeu as ${int(ci.limite)} · pausado ${haQuanto(ci.pausado_em)}` : `${int(ci.vendidas)} de ${int(ci.limite)} vendidas · faltam ${int(ci.restante ?? ci.limite)}`}</div>
          ${ci.estado === "erro" && ci.erro ? `<div class="sec-txt" style="color:var(--critico)">${esc(ci.erro)}</div>` : ""}</div>
        <div class="isca-acoes"><span class="pill ${cls}">${txt}</span>${d.demonstracao && ci.estado === "vendendo" && podeEditar() ? `<button class="sec" data-venda="${ci.id}" title="Só na demonstração: finge que um cliente comprou">+1 venda (teste)</button>` : ""}</div></div>`;
    };
    const cartao = (c) => `<article class="cartao-loja ${c.itens.some((i) => i.estado === "erro") ? "critico" : c.estado === "ativa" ? "" : ""}" data-campanha="${c.id}">
      <header><div><span class="nota">Campanha nº ${c.id} · ${esc(c.criado_por || "")} · ${haQuanto(c.criada_em)}${c.origem !== "painel" ? " · pelo WhatsApp" : ""}</span><div><b>${esc(c.nome)}</b></div></div>
        <span class="pill ${c.estado === "ativa" ? "ok" : "neutro"}">${c.estado === "ativa" ? "Ativa" : "Encerrada"}</span></header>
      ${c.texto ? `<blockquote class="citacao">“${esc(c.texto)}”</blockquote>` : ""}
      <div class="lista-iscas">${c.itens.map((ci) => linhaItem(c, ci)).join("")}</div>
      ${c.estado === "ativa" ? `<div class="acoes"><button class="sec" data-atualizar="${c.id}">${ico("sync")} Atualizar agora</button>${podeEditar() ? `<button class="sec" data-encerrar="${c.id}">Encerrar campanha</button>` : ""}</div>` : ""}</article>`;

    el.innerHTML = `<div class="cabeca"><div><h1>Campanhas isca</h1><p class="sub">Diga em português qual produto isca vai vender até quantas unidades. Ao chegar no limite, o iFood pausa o item sozinho e você recebe o aviso.</p></div></div>
      ${d.demonstracao ? `<div class="alerta info" style="margin-bottom:14px"><span><b>Demonstração.</b> As lojas ainda não estão ligadas ao iFood de verdade. Use “+1 venda (teste)” para ver a isca esgotar e ser pausada.</span></div>` : ""}
      ${podeEditar() ? `<form class="cartao grade" id="f-agente" style="margin-bottom:18px">
        <label>O que você quer fazer?<textarea name="texto" rows="2" maxlength="2000" required style="min-height:0" placeholder="Ex.: na Açaí Centro, pausa o açaí 300ml quando vender 50"></textarea></label>
        <div class="chips">${EXEMPLOS.map((x) => `<button type="button" class="chip" data-exemplo="${esc(x)}">${esc(x)}</button>`).join("")}</div>
        <div class="acoes"><button>Entender pedido</button></div>
        <div id="entendido"></div>
        <p class="nota">Também funciona pelo WhatsApp: mande a mesma frase para o número da Locus (com seu número salvo em Pedidos do WhatsApp), ou escreva no grupo da loja, sem precisar dizer o nome dela.</p></form>` : ""}
      <div class="abas" role="tablist">${[["ativa", "Ativas", d.ativas], ["encerrada", "Encerradas"]].map(([k, t, n]) => `<button role="tab" aria-selected="${k === aba}" class="${k === aba ? "ativo" : ""}" data-aba="${k}">${t}${n != null ? ` <span class="contador">${n}</span>` : ""}</button>`).join("")}</div>
      <div class="lista-cartoes">${d.itens.map(cartao).join("") || `<div class="cartao">${vazio(aba === "ativa" ? "Nenhuma campanha ativa" : "Nenhuma campanha encerrada ainda", aba === "ativa" ? "Peça acima, por exemplo: “na Açaí Centro, pausa o açaí 300ml quando vender 50”." : "")}</div>`}</div>`;

    $$("[data-aba]", el).forEach((b) => b.addEventListener("click", () => (location.hash = "#/campanhas" + (b.dataset.aba === "encerrada" ? "?aba=encerradas" : ""))));
    const form = $("#f-agente", el), caixa = $("#entendido", el);
    $$("[data-exemplo]", el).forEach((b) => b.addEventListener("click", () => { form.texto.value = b.dataset.exemplo; form.texto.focus(); caixa.innerHTML = ""; }));
    const concluir = (r) => { cache.clear(); caixa.innerHTML = `<div class="alerta ${r.ok ? "ok" : "atencao"}"><span>${esc(r.resposta).replace(/\*/g, "").replace(/\n/g, "<br>")}</span></div>`; if (r.ok && r.entendido !== "consulta") { form.texto.value = ""; setTimeout(() => render({ manter: true }), 1800); } };
    form?.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const texto = form.texto.value.trim();
      try {
        const p = await api("/api/campanhas/entender", { method: "POST", body: { texto } });
        if (!p.tipo) { caixa.innerHTML = `<div class="alerta atencao"><span>Não entendi como pedido de campanha. Diga a loja, o produto e depois de quantas vendas pausar. Ex.: “na Açaí Centro, pausa o açaí 300ml quando vender 50”.</span></div>`; return; }
        if (p.tipo !== "limite") return concluir(await api("/api/campanhas/pedir", { method: "POST", body: { texto } }));
        if (!p.acoes.length) { caixa.innerHTML = `<div class="alerta atencao"><span>${esc(p.duvida)}</span></div>`; return; }
        caixa.innerHTML = `<div class="cartao grade" style="background:transparent"><div class="rotulo">Entendi assim. Confira e confirme:</div>
          <div class="lista-acoes edita">${p.acoes.map((a, i) => `<label class="linha-acao"><input type="checkbox" checked data-incluir="${i}" aria-label="Incluir">
            <span><b>${esc(a.item)}</b><span class="sec-txt"> · ${esc(a.loja)} · pausar depois de</span></span><input type="number" min="1" max="99999" step="1" value="${a.limite}" data-limite="${i}" style="width:96px" aria-label="Limite de vendas de ${esc(a.item)}"></label>`).join("")}</div>
          ${p.duvida ? `<p class="nota" style="color:var(--atencao)">${esc(p.duvida)}</p>` : ""}
          <div class="acoes"><button type="button" class="sec" data-cancelar>Cancelar</button><button type="button" data-confirmar>Confirmar e aplicar no iFood</button></div></div>`;
        $("[data-cancelar]", caixa).addEventListener("click", () => (caixa.innerHTML = ""));
        $("[data-confirmar]", caixa).addEventListener("click", async (e) => {
          const acoes = p.acoes.map((a, i) => ({ item_id: a.item_id, limite: Number($(`[data-limite="${i}"]`, caixa).value), incluir: $(`[data-incluir="${i}"]`, caixa).checked }))
            .filter((a) => a.incluir).map(({ item_id, limite }) => ({ item_id, limite }));
          if (!acoes.length) return toast("Marque pelo menos um produto.", true);
          if (acoes.some((a) => !(a.limite >= 1))) return toast("Confira os limites: cada um precisa ser 1 ou mais.", true);
          e.currentTarget.disabled = true;
          try {
            const c = await api("/api/campanhas", { method: "POST", body: { acoes, texto } });
            const falhas = c.itens.filter((x) => x.estado === "erro");
            concluir({ ok: !falhas.length, entendido: "limite", resposta: falhas.length ? `Campanha nº ${c.id} criada, mas o iFood recusou: ${falhas.map((x) => x.item).join(", ")}.` : `Feito! Campanha nº ${c.id} ativa. Aviso quando cada isca esgotar.` });
          } catch (err) { e.currentTarget.disabled = false; toast(err.message, true); }
        });
      } catch (e) { toast(e.message, true); }
    });
    $$("[data-atualizar]", el).forEach((b) => b.addEventListener("click", async () => {
      b.disabled = true;
      try { await api(`/api/campanhas/${b.dataset.atualizar}/atualizar`, { method: "POST" }); cache.clear(); toast("Vendas atualizadas com o iFood."); render({ manter: true }); }
      catch (e) { b.disabled = false; toast(e.message, true); }
    }));
    $$("[data-venda]", el).forEach((b) => b.addEventListener("click", async () => {
      b.disabled = true;
      try {
        const c = await api(`/api/campanhas/itens/${b.dataset.venda}/simular-venda`, { method: "POST", body: { quantidade: 1 } });
        const ci = c.itens.find((x) => String(x.id) === b.dataset.venda);
        cache.clear();
        toast(ci.estado === "esgotado" ? `${ci.item} atingiu o limite e foi pausado no iFood.` : `${ci.item}: ${ci.vendidas} de ${ci.limite} vendidas.`);
        render({ manter: true });
      } catch (e) { b.disabled = false; toast(e.message, true); }
    }));
    $$("[data-encerrar]", el).forEach((b) => b.addEventListener("click", () => {
      const c = d.itens.find((x) => String(x.id) === b.dataset.encerrar);
      modal(`<h2>Encerrar a campanha nº ${c.id}</h2><form id="f-encerrar" class="grade"><p class="nota">Os produtos voltam a vender sem limite. Os que já esgotaram continuam pausados, a não ser que você marque abaixo.</p>
        <label class="linha-check"><input type="checkbox" name="reativar"> Voltar a vender os que já foram pausados</label>
        <div class="acoes"><button type="button" class="sec" data-fechar>Cancelar</button><button>Encerrar</button></div></form>`);
      $("#f-encerrar").addEventListener("submit", async (ev) => {
        ev.preventDefault();
        try { await api(`/api/campanhas/${c.id}/encerrar`, { method: "POST", body: { reativar: ev.target.reativar.checked } }); fecharModal(); cache.clear(); toast(`Campanha nº ${c.id} encerrada.`); render({ manter: true }); }
        catch (e) { toast(e.message, true); }
      });
    }));
  },

  async noticias(el, slug) {
    if (slug) {
      const n = await api(`/api/noticias/${encodeURIComponent(slug)}`);
      definirMigalha(["Notícias", n.titulo.replace(/[,:]$/, "")], "#/noticias");
      el.innerHTML = `<article class="materia">
        <a class="voltar" href="#/noticias">${ico("voltar")} Todas as notícias</a>
        <div class="meta"><span class="pill locus semponto">${esc(n.categoria)}</span><span>${dataLonga(n.data)}</span><span class="tempo">${ico("relogio")} ${n.leitura} min de leitura</span></div>
        <h1 class="grande">${tituloNoticia(n)}</h1>
        <p class="olho">${esc(n.resumo)}</p>
        <figure class="capa-materia"><img src="${esc(n.capa)}" alt="" width="1536" height="1024"></figure>
        <div class="texto">${n.corpo.map((b) => b.tipo === "h" ? `<h2>${esc(b.conteudo)}</h2>` : b.tipo === "lista" ? `<ul>${b.conteudo.map((i) => `<li>${esc(i)}</li>`).join("")}</ul>` : `<p>${esc(b.conteudo)}</p>`).join("")}
          <p class="assinatura">${esc(n.autor)}</p></div>
      </article>
      ${n.outras.length ? `<section class="mt2"><div class="titulo-secao"><h2>Continue lendo</h2><a href="#/noticias">Ver todas ${ico("seta")}</a></div>
        <div class="grade g-noticias">${n.outras.map((o) => cartaoNoticia(o)).join("")}</div></section>` : ""}`;
      return;
    }
    const d = await api("/api/noticias");
    const cat = query().get("c") || "";
    const cats = [...new Set(d.noticias.map((n) => n.categoria))];
    const lista = cat ? d.noticias.filter((n) => n.categoria === cat) : d.noticias;
    const [primeira, ...resto] = lista;
    el.innerHTML = `<header class="capa-secao">
        <span class="selo">Notícias</span>
        <h1 class="enorme">O que há de novo <em>no Locus Hub.</em></h1>
        <p class="sub">Novidades do painel e orientações da equipe, em textos curtos para ler entre uma loja e outra.</p>
        <nav class="pilulas" aria-label="Assuntos"><a href="#/noticias" class="${cat ? "" : "ativo"}">Tudo</a>${cats.map((c) => `<a href="#/noticias?c=${encodeURIComponent(c)}" class="${c === cat ? "ativo" : ""}">${esc(c)}</a>`).join("")}</nav>
      </header>
      ${primeira ? cartaoNoticia(primeira, "destaque") : `<div class="cartao">${vazio("Nenhuma notícia neste assunto", "Escolha outro assunto acima.")}</div>`}
      ${resto.length ? `<div class="grade g-noticias mt2">${resto.map((n) => cartaoNoticia(n)).join("")}</div>` : ""}`;
  },

  async usuarios(el) {
    const us = await api("/api/usuarios", { semCache: true });
    const gestores = us.filter((u) => u.papel === "gestor");
    const camposPapel = (u = {}) => `<label>O que esta pessoa pode fazer<select name="papel">
        <option value="gestor" ${u.papel === "gestor" ? "selected" : ""}>Gestor de carteira: vê e edita só as lojas dele</option>
        <option value="leitura" ${u.papel === "leitura" ? "selected" : ""}>Leitura: acompanha a carteira de um gestor, sem editar</option>
        <option value="admin" ${u.papel === "admin" ? "selected" : ""}>Administrador: vê e edita a empresa toda</option></select></label>
      <label data-so-leitura>Carteira que ela acompanha<select name="carteira_de_id"><option value="">Escolha um gestor</option>${gestores.map((g) => `<option value="${g.id}" ${g.id === u.carteira_de_id ? "selected" : ""}>${esc(g.nome)}</option>`).join("")}</select></label>`;
    const ligarPapel = (form) => {
      const alternar = () => $("[data-so-leitura]", form).classList.toggle("hidden", form.papel.value !== "leitura");
      form.papel.addEventListener("change", alternar); alternar();
    };
    el.innerHTML = `<div class="cabeca"><div><h1>Equipe</h1><p class="sub">Quem entra no Locus Hub e o que cada pessoa enxerga.</p></div><button id="novo">Adicionar pessoa</button></div>
      <div class="cartao"><div class="tabela"><table class="empilha"><thead><tr><th>Nome</th><th>Acesso</th><th>Carteira</th><th class="num">Lojas</th><th>Situação</th><th></th></tr></thead><tbody>
      ${us.map((u) => `<tr class="${u.ativo ? "" : "inativo"}"><td data-rot="Nome"><div style="display:flex;gap:10px;align-items:center"><span class="avatar" style="width:28px;height:28px;font-size:11px">${esc(iniciais(u.nome))}</span><div><strong>${esc(u.nome)}</strong>${u.id === estado.usuario.id ? ' <span class="nota">(você)</span>' : ""}<div class="sec-txt">${esc(u.email)}</div></div></div></td>
        <td data-rot="Acesso"><span class="pill ${u.papel === "admin" ? "locus" : "neutro"} semponto">${esc(PAPEL[u.papel] || u.papel)}</span></td><td data-rot="Carteira">${u.papel === "admin" ? "Empresa toda" : u.papel === "gestor" ? "A própria" : esc(us.find((g) => g.id === u.carteira_de_id)?.nome || "Nenhuma (não vê lojas)")}</td><td class="num" data-rot="Lojas">${u.papel === "gestor" ? u.lojas : "–"}</td>
        <td data-rot="Situação">${u.ativo ? '<span class="pill ok">Ativo</span>' : '<span class="pill neutro">Desativado</span>'}</td>
        <td><button class="sec" data-editar-usuario="${u.id}">Editar</button></td></tr>`).join("")}
      </tbody></table></div></div>`;
    $$("[data-editar-usuario]", el).forEach((b) => b.addEventListener("click", () => {
      const u = us.find((x) => String(x.id) === b.dataset.editarUsuario), eu = u.id === estado.usuario.id;
      modal(`<h2>${esc(u.nome)}</h2><form id="f-edit" class="grade"><label>Nome<input name="nome" required value="${esc(u.nome)}"></label>
        ${eu ? '<p class="nota">Você não pode mudar o próprio acesso. Para trocar sua senha, clique no seu nome no menu.</p>' : `${camposPapel(u)}
        <label>Nova senha (deixe em branco para manter)<input name="senha" type="text" minlength="8" autocomplete="off" placeholder="Mínimo de 8 caracteres"></label>
        <label class="linha-check"><input type="checkbox" name="ativo" ${u.ativo ? "checked" : ""}> Pode entrar no Locus Hub</label>`}
        <div class="acoes"><button type="button" class="sec" data-fechar>Cancelar</button><button>Salvar</button></div></form>`);
      const form = $("#f-edit");
      if (!eu) ligarPapel(form);
      form.addEventListener("submit", async (ev) => {
        ev.preventDefault();
        const corpo = { nome: form.nome.value.trim() };
        if (!eu) {
          Object.assign(corpo, { papel: form.papel.value, ativo: form.ativo.checked, carteira_de_id: form.papel.value === "leitura" ? Number(form.carteira_de_id.value) || null : null });
          if (form.senha.value.trim()) corpo.senha = form.senha.value.trim();
          if (corpo.papel === "leitura" && !corpo.carteira_de_id) return toast("Escolha a carteira que esta pessoa vai acompanhar.", true);
        }
        try { await api(`/api/usuarios/${u.id}`, { method: "PATCH", body: corpo }); fecharModal(); toast(corpo.senha ? "Salvo. Passe a nova senha para a pessoa." : "Salvo."); render({ manter: true }); }
        catch (e) { toast(e.message, true); }
      });
    }));
    $("#novo").addEventListener("click", () => {
      modal(`<h2>Adicionar pessoa</h2><form id="f-user" class="grade">
        <label>Nome<input name="nome" required></label><label>E-mail<input name="email" type="email" required autocapitalize="none"></label>
        <label>Senha inicial<input name="senha" type="text" minlength="8" required autocomplete="off" placeholder="Mínimo de 8 caracteres"></label>
        ${camposPapel()}
        <p class="nota">Passe o e-mail e a senha para a pessoa. Ela pode trocar a senha depois, clicando no próprio nome no menu.</p>
        <div class="acoes"><button type="button" class="sec" data-fechar>Cancelar</button><button>Adicionar</button></div></form>`);
      const form = $("#f-user");
      ligarPapel(form);
      form.nome.focus();
      form.addEventListener("submit", async (ev) => {
        ev.preventDefault();
        const f = Object.fromEntries(new FormData(ev.target));
        f.email = (f.email || "").trim();
        f.senha = (f.senha || "").trim();
        f.carteira_de_id = f.papel === "leitura" && f.carteira_de_id ? Number(f.carteira_de_id) : null;
        if (f.papel === "leitura" && !f.carteira_de_id) return toast("Escolha a carteira que esta pessoa vai acompanhar.", true);
        if (f.senha.length < 8) return toast("A senha precisa ter pelo menos 8 caracteres.", true);
        try { await api("/api/usuarios", { method: "POST", body: f }); fecharModal(); toast(`${primeiroNome(f.nome)} já pode entrar no Locus Hub.`); render(); }
        catch (e) { toast(e.message, true); }
      });
    });
  },
};

// ---------- cardápio: itens ----------
const CANAL = { WHITELABEL: "site da loja", INDOOR: "consumo no local", DEFAULT: "iFood" };
// ---------- cardápio: criar categoria e item, canais e horário ----------
const DIAS_SEMANA = [["monday", "Seg"], ["tuesday", "Ter"], ["wednesday", "Qua"], ["thursday", "Qui"], ["friday", "Sex"], ["saturday", "Sáb"], ["sunday", "Dom"]];
const contador = (id, max) => `<span class="nota" data-conta="${id}" data-max="${max}"></span>`;
function ligarContadores(raiz) {
  $$("[data-conta]", raiz).forEach((s) => {
    const campo = $("#" + s.dataset.conta, raiz);
    const atualizar = () => { const n = campo.value.length, m = Number(s.dataset.max); s.textContent = `${n}/${m}`; s.classList.toggle("erro", n > m); };
    campo.addEventListener("input", atualizar); atualizar();
  });
}
function erroModal(msg) { const e = $(".modal [data-erro]"); if (e) { e.textContent = msg; e.classList.toggle("hidden", !msg); if (msg) e.scrollIntoView({ block: "nearest" }); } }

function htmlHorarios(horarios) {
  const linhas = horarios?.length ? horarios : [{ dias: DIAS_SEMANA.map(([d]) => d), inicio: "11:00", fim: "23:00" }];
  const restrito = !!horarios?.length;
  return `<fieldset class="bloco-form"><legend>Quando o item aparece</legend>
    <label class="linha-check"><input type="radio" name="hor-modo" value="sempre" ${restrito ? "" : "checked"}> Sempre que a loja estiver aberta</label>
    <label class="linha-check"><input type="radio" name="hor-modo" value="restrito" ${restrito ? "checked" : ""}> Só em alguns dias e horários</label>
    <div data-horarios class="${restrito ? "" : "hidden"}">${linhas.map(linhaHorario).join("")}<button type="button" class="link" data-add-horario>+ Outro horário</button></div></fieldset>`;
}
function linhaHorario(h) {
  return `<div class="linha-horario" data-horario><div class="dias">${DIAS_SEMANA.map(([d, r]) => `<label><input type="checkbox" value="${d}" ${h.dias.includes(d) ? "checked" : ""}>${r}</label>`).join("")}</div>
    <label class="nota">das <input type="time" data-ini value="${h.inicio}"></label><label class="nota">às <input type="time" data-fim value="${h.fim}"></label><button type="button" class="link" data-rem title="Remover este horário">Remover</button></div>`;
}
function ligarHorarios(raiz) {
  $$("[name=hor-modo]", raiz).forEach((r) => r.addEventListener("change", () => $("[data-horarios]", raiz).classList.toggle("hidden", r.value === "sempre" && r.checked)));
  raiz.addEventListener("click", (e) => {
    if (e.target.closest("[data-add-horario]")) e.target.closest("[data-add-horario]").insertAdjacentHTML("beforebegin", linhaHorario({ dias: [], inicio: "11:00", fim: "15:00" }));
    if (e.target.closest("[data-horario] [data-rem]")) e.target.closest("[data-horario]").remove();
  });
}
function lerHorarios(raiz) {
  if ($("[name=hor-modo]:checked", raiz).value === "sempre") return [];
  return $$("[data-horario]", raiz).map((l) => ({ dias: $$(".dias input:checked", l).map((c) => c.value), inicio: $("[data-ini]", l).value, fim: $("[data-fim]", l).value }));
}

function htmlCanais(item) {
  const atual = Object.fromEntries((item?.canais_detalhe || []).map((c) => [c.contexto, c]));
  return `<fieldset class="bloco-form"><legend>Preço e situação em outros canais ${dica("Entrega pelo iFood usa o preço principal. Aqui você muda só o cardápio digital da loja ou o consumo no local. Deixe em branco para seguir o preço principal.")}</legend>
    ${[["WHITELABEL", "Cardápio digital"], ["INDOOR", "Consumo no local"]].map(([k, r]) => `<div class="linha-canal" data-canal="${k}"><b>${r}</b>
      <span class="campo-preco"><span>R$</span><input type="number" step="0.01" min="0.01" inputmode="decimal" data-cpreco value="${atual[k]?.preco ?? ""}" placeholder="igual" aria-label="Preço em ${r}"></span>
      <select data-cstatus aria-label="Situação em ${r}"><option value="">Igual à entrega</option><option value="AVAILABLE" ${atual[k]?.status === "AVAILABLE" ? "selected" : ""}>À venda</option><option value="UNAVAILABLE" ${atual[k]?.status === "UNAVAILABLE" ? "selected" : ""}>Pausado</option></select></div>`).join("")}</fieldset>`;
}
function lerCanais(raiz) {
  return $$("[data-canal]", raiz).map((l) => ({ contexto: l.dataset.canal, preco: $("[data-cpreco]", l).value ? Number($("[data-cpreco]", l).value) : null, status: $("[data-cstatus]", l).value || null })).filter((c) => c.preco != null || c.status);
}

function htmlGrupo() {
  return `<div class="grupo-comp" data-grupo><div class="linha-grupo"><label>Nome do grupo<input data-gnome maxlength="100" placeholder="Ex.: Escolha a bebida"></label>
    <label><span>Mínimo ${dica("Quantas opções o cliente é obrigado a escolher. 0 = opcional.")}</span><input type="number" data-gmin min="0" value="0"></label><label>Máximo<input type="number" data-gmax min="1" value="1"></label>
    <button type="button" class="link" data-rem-grupo>Remover grupo</button></div>
    <div data-opcoes>${htmlOpcao()}${htmlOpcao()}</div><button type="button" class="link" data-add-opcao>+ Opção</button></div>`;
}
const htmlOpcao = () => `<div class="linha-opcao" data-opcao><input data-onome maxlength="100" placeholder="Nome da opção" aria-label="Nome da opção"><span class="campo-preco"><span>+ R$</span><input type="number" step="0.01" min="0" data-opreco value="0" aria-label="Preço adicional"></span>
  <select data-ostatus aria-label="Situação da opção"><option value="AVAILABLE">Ativo</option><option value="UNAVAILABLE">Pausado</option></select>
  <label class="botao-foto" title="Foto da opção">Foto<input type="file" accept="image/jpeg,image/png" data-ofoto hidden></label><button type="button" class="link" data-rem-opcao aria-label="Remover opção">×</button></div>`;
function ligarGrupos(raiz) {
  raiz.addEventListener("change", (e) => {
    const f = e.target.closest("[data-ofoto]");
    if (f) f.parentElement.firstChild.textContent = f.files[0] ? "Foto ✓" : "Foto";
  });
  raiz.addEventListener("click", (e) => {
    const t = e.target;
    if (t.closest("[data-add-grupo]")) $("[data-grupos]", raiz).insertAdjacentHTML("beforeend", htmlGrupo());
    if (t.closest("[data-rem-grupo]")) t.closest("[data-grupo]").remove();
    if (t.closest("[data-add-opcao]")) $("[data-opcoes]", t.closest("[data-grupo]")).insertAdjacentHTML("beforeend", htmlOpcao());
    if (t.closest("[data-rem-opcao]")) t.closest("[data-opcao]").remove();
  });
}
const lerGrupos = (raiz) => $$("[data-grupo]", raiz).map((g) => ({
  nome: $("[data-gnome]", g).value.trim(), min: Number($("[data-gmin]", g).value || 0), max: Number($("[data-gmax]", g).value || 1),
  opcoes: $$("[data-opcao]", g).map((o) => ({ nome: $("[data-onome]", o).value.trim(), preco: Number($("[data-opreco]", o).value || 0), status: $("[data-ostatus]", o)?.value || "AVAILABLE", _arquivo: $("[data-ofoto]", o)?.files[0] || null })).filter((o) => o.nome),
}));

// Confere no navegador o mesmo que o servidor confere: nada inválido sai daqui.
function validarItemTela(d) {
  if (!d.nome) return "Preencha o nome do item.";
  if (d.nome.length > 100) return "O nome pode ter no máximo 100 caracteres.";
  if (d.descricao.length > 500) return "A descrição pode ter no máximo 500 caracteres.";
  if (!(d.preco > 0)) return "Informe um preço maior que zero.";
  for (const g of d.complementos) {
    if (!g.nome) return "Dê um nome a cada grupo de complementos.";
    if (!g.opcoes.length) return `O grupo “${g.nome}” precisa de pelo menos uma opção.`;
    if (g.min > g.max || g.max < 1) return `No grupo “${g.nome}”, o mínimo precisa ser menor ou igual ao máximo.`;
    if (g.min > g.opcoes.length) return `No grupo “${g.nome}”, o mínimo é maior que o número de opções.`;
  }
  for (const h of d.horarios || []) {
    if (!h.dias.length) return "Marque pelo menos um dia em cada horário.";
    if (!h.inicio || !h.fim || h.inicio >= h.fim) return "Em cada horário, o início precisa ser antes do fim.";
  }
  return "";
}

// ---------- Operação no iFood (módulo Merchant): pausas e horários ----------
const STATUS_OP = { aberta: "Aberta", fechada_expediente: "Fechada (fora do horário)", pausa: "Pausada", pdv_desconectado: "Desconectada", penalidade: "Com penalidade", repasse_bloqueado: "Repasse bloqueado" };
const DIA_PT = { MONDAY: "Segunda", TUESDAY: "Terça", WEDNESDAY: "Quarta", THURSDAY: "Quinta", FRIDAY: "Sexta", SATURDAY: "Sábado", SUNDAY: "Domingo" };
const hhmm = (iso) => comoData(iso).toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });

// O iFood leva alguns segundos para listar uma pausa recém-criada ou tirar uma recém-removida.
// Guardamos o que foi feito nesta tela para a lista não "desfazer" a ação enquanto isso.
const pausasRecentes = { criadas: new Map(), removidas: new Set() };

async function carregarOperacao(l, editavel) {
  const caixa = $("#operacao");
  if (!caixa) return;
  let op;
  try { op = await api(`/api/lojas/${l.id}/operacao`, { semCache: true }); }
  catch (e) { caixa.querySelector(".esqueleto")?.replaceWith(Object.assign(document.createElement("p"), { className: "nota", textContent: e.message })); return; }
  for (const [id, { p, t }] of pausasRecentes.criadas) {
    if (Date.now() - t < 60000 && !op.pausas.some((x) => x.id === id)) op.pausas.push(p);
  }
  op.pausas = op.pausas.filter((p) => !pausasRecentes.removidas.has(p.id));
  const porDia = Object.keys(DIA_PT).map((d) => [d, op.horarios.filter((h) => h.dia === d)]);
  caixa.innerHTML = `<div class="topo-cartao"><h2>Operação no iFood</h2><div class="filtros"><button class="sec" id="op-detalhe">Dados no iFood</button>${editavel ? `<button class="sec" id="op-pausar">Pausar a loja</button><button class="sec" id="op-horarios">Editar horários</button>` : ""}</div></div>
    <p class="sec-txt">Situação agora no iFood: <b>${esc(STATUS_OP[op.status] || op.status)}</b>${op.status_detalhe ? ` · ${esc(op.status_detalhe)}` : ""}</p>
    <div class="grade g-loja"><div><h3>Pausas</h3>${op.pausas.length ? `<ul class="linha-tempo">${op.pausas.map((p) => `<li><div><b>${esc(p.motivo)}</b><div class="sec-txt">De ${hhmm(p.inicio)} até ${hhmm(p.fim)}</div></div>${editavel ? `<button class="link" data-remover-pausa="${esc(p.id)}">Remover pausa</button>` : ""}</li>`).join("")}</ul>` : '<p class="sec-txt">Nenhuma pausa ativa ou agendada. A loja recebe pedidos no horário dela.</p>'}</div>
    <div><h3>Horários de funcionamento</h3><dl class="dl">${porDia.map(([d, ts]) => `<dt>${DIA_PT[d]}</dt><dd>${ts.length ? ts.map((t) => `${t.inicio} às ${t.fim}`).join(" · ") : '<span class="sec-txt">Fechada</span>'}</dd>`).join("")}</dl></div></div>`;
  $("#op-pausar", caixa)?.addEventListener("click", () => modalPausa(l, editavel));
  $("#op-detalhe", caixa).addEventListener("click", async (e) => {
    const bt = e.currentTarget;
    bt.disabled = true;
    try {
      const d = await api(`/api/lojas/${l.id}/ifood-detalhe`, { semCache: true });
      modal(`<h2>Dados da loja no iFood</h2><dl class="dl"><dt>Nome</dt><dd>${esc(d.nome || "–")}</dd><dt>Razão social</dt><dd>${esc(d.razao_social || "–")}</dd>
        ${d.descricao ? `<dt>Descrição</dt><dd>${esc(d.descricao)}</dd>` : ""}<dt>Tipo</dt><dd>${esc(d.tipo || "–")}</dd><dt>Situação</dt><dd>${esc(d.situacao || "–")}</dd>
        ${d.ticket_medio != null ? `<dt>Ticket médio</dt><dd>${brl(d.ticket_medio)}</dd>` : ""}<dt>Endereço</dt><dd>${esc(d.endereco || "–")}</dd>
        <dt>Operações</dt><dd>${d.operacoes.map((o) => `${esc(o.nome)}${o.canais.length ? ` (${esc(o.canais.join(", "))})` : ""}`).join("<br>") || "–"}</dd>
        <dt>Código iFood</dt><dd class="sec-txt quebra">${esc(d.id || "")}</dd></dl><div class="acoes"><button data-fechar>Fechar</button></div>`);
    } catch (err) { toast(err.message, true); }
    bt.disabled = false;
  });
  $("#op-horarios", caixa)?.addEventListener("click", () => modalHorarios(l, op.horarios, editavel));
  caixa.querySelectorAll("[data-remover-pausa]").forEach((b) => b.addEventListener("click", async () => {
    b.disabled = true;
    try { await api(`/api/lojas/${l.id}/pausas/${encodeURIComponent(b.dataset.removerPausa)}`, { method: "DELETE" }); pausasRecentes.removidas.add(b.dataset.removerPausa); toast("Pausa removida. A loja volta a receber pedidos no horário dela."); carregarOperacao(l, editavel); }
    catch (e) { toast(e.message, true); b.disabled = false; }
  }));
}

function modalPausa(l, editavel) {
  modal(`<h2>Pausar a loja · ${esc(l.nome)}</h2><p class="nota">Durante a pausa a loja não recebe pedidos no iFood.</p>
    <label>Motivo<input id="pausa-motivo" maxlength="255" placeholder="Ex.: falta de entregador, cozinha cheia"></label>
    <label>Por quanto tempo<select id="pausa-min">${[[15, "15 minutos"], [30, "30 minutos"], [60, "1 hora"], [120, "2 horas"], [240, "4 horas"], [1440, "1 dia"]].map(([v, t]) => `<option value="${v}" ${v === 30 ? "selected" : ""}>${t}</option>`).join("")}</select></label>
    <p class="erro hidden" data-erro role="alert"></p><div class="acoes"><button class="sec" data-fechar>Cancelar</button><button id="pausa-salvar">Pausar no iFood</button></div>`);
  $("#pausa-salvar").addEventListener("click", async (e) => {
    const motivo = $("#pausa-motivo").value.trim();
    if (!motivo) return erroModal("Escreva o motivo da pausa.");
    e.currentTarget.disabled = true;
    try { const p = await api(`/api/lojas/${l.id}/pausas`, { method: "POST", body: { motivo, minutos: Number($("#pausa-min").value) } }); pausasRecentes.criadas.set(p.id, { p, t: Date.now() }); fecharModal(); toast(`Loja pausada no iFood até ${hhmm(p.fim)}.`); carregarOperacao(l, editavel); }
    catch (err) { erroModal(err.message); e.currentTarget.disabled = false; }
  });
}

function modalHorarios(l, horarios, editavel) {
  const linha = (d, t = {}) => `<div class="linha-turno filtros" data-dia="${d}"><b style="min-width:70px">${DIA_PT[d]}</b><input type="time" data-ini value="${t.inicio || ""}"> às <input type="time" data-fim value="${t.fim || ""}"><button type="button" class="link" data-tirar>Tirar</button></div>`;
  const dias = Object.keys(DIA_PT);
  modal(`<h2>Horários de funcionamento · ${esc(l.nome)}</h2><p class="nota">Um dia sem turno fica fechado. Fim menor que o início passa da meia-noite (ex.: 18:00 às 02:00).</p>
    <div id="turnos">${dias.map((d) => { const ts = horarios.filter((h) => h.dia === d); return (ts.length ? ts : [{}]).map((t) => linha(d, t)).join(""); }).join("")}</div>
    <label>Adicionar turno em<select id="turno-dia">${dias.map((d) => `<option value="${d}">${DIA_PT[d]}</option>`).join("")}</select></label><button type="button" class="sec" id="turno-add">Adicionar turno</button>
    <p class="erro hidden" data-erro role="alert"></p><div class="acoes"><button class="sec" data-fechar>Cancelar</button><button id="hor-salvar">Salvar no iFood</button></div>`);
  const f = $(".modal");
  f.addEventListener("click", (e) => { if (e.target.closest("[data-tirar]")) e.target.closest(".linha-turno").remove(); });
  $("#turno-add").addEventListener("click", () => {
    const d = $("#turno-dia").value;
    const ultimos = f.querySelectorAll(`.linha-turno[data-dia="${d}"]`);
    const ref = ultimos[ultimos.length - 1] || [...f.querySelectorAll(".linha-turno")].find((x) => dias.indexOf(x.dataset.dia) > dias.indexOf(d));
    const novo = document.createRange().createContextualFragment(linha(d));
    if (ultimos.length) ref.after(novo); else if (ref) ref.before(novo); else $("#turnos").append(novo);
  });
  $("#hor-salvar").addEventListener("click", async (e) => {
    const turnos = [...f.querySelectorAll(".linha-turno")].map((x) => ({ dia: x.dataset.dia, inicio: $("[data-ini]", x).value, fim: $("[data-fim]", x).value })).filter((t) => t.inicio || t.fim);
    if (turnos.some((t) => !t.inicio || !t.fim)) return erroModal("Preencha o início e o fim de cada turno, ou tire o turno.");
    if (!turnos.length) return erroModal("Informe pelo menos um turno de funcionamento.");
    e.currentTarget.disabled = true;
    try { await api(`/api/lojas/${l.id}/horarios`, { method: "PUT", body: { turnos } }); fecharModal(); toast("Horários salvos no iFood."); carregarOperacao(l, editavel); }
    catch (err) { erroModal(err.message); e.currentTarget.disabled = false; }
  });
}

// ---------- Fotos e complementos (checklist de homologação do Catálogo) ----------
// A foto é reduzida no navegador (até 1200 px, JPEG) antes de subir: fica bem abaixo do limite de 5 MB do iFood.
function lerFoto(arquivo) {
  return new Promise((ok, erro) => {
    if (!/^image\/(jpeg|png)$/.test(arquivo.type)) return erro(new Error("Use uma foto JPG ou PNG."));
    const img = new Image();
    img.onload = () => {
      const escala = Math.min(1, 1200 / Math.max(img.width, img.height));
      const c = document.createElement("canvas");
      c.width = Math.round(img.width * escala); c.height = Math.round(img.height * escala);
      const ctx = c.getContext("2d"); ctx.fillStyle = "#fff"; ctx.fillRect(0, 0, c.width, c.height); ctx.drawImage(img, 0, 0, c.width, c.height);
      URL.revokeObjectURL(img.src); ok(c.toDataURL("image/jpeg", 0.88));
    };
    img.onerror = () => erro(new Error("Não consegui abrir essa foto. Escolha outro arquivo."));
    img.src = URL.createObjectURL(arquivo);
  });
}
async function subirFoto(lojaId, arquivo) {
  return api(`/api/lojas/${lojaId}/imagens`, { method: "POST", body: { imagem: await lerFoto(arquivo) } });
}

function fotoEComplementos(item) {
  const lojaId = estado.lojaCardapio;
  const opcoes = item.complementos.flatMap((g) => (g.itens || []).map((o) => ({ ...o, grupo: g.nome })));
  modal(`<h2>Foto e complementos · ${esc(item.nome)}</h2>
    <fieldset class="bloco-form"><legend>Foto do item</legend><div class="linha-foto">${item.foto ? `<img class="foto-media" src="${esc(item.foto)}" alt="">` : `<span class="nota">${item.tem_foto ? "Este item tem foto no iFood." : "Este item ainda não tem foto."}</span>`}
      <input type="file" id="fc-foto" accept="image/jpeg,image/png"><button class="sec" id="fc-foto-salvar">Trocar foto no iFood</button></div></fieldset>
    <fieldset class="bloco-form"><legend>Complementos</legend>${opcoes.length ? opcoes.map((o) => `<div class="linha-opcao-ed" data-op="${esc(o.id)}">
      ${o.foto ? `<img class="mini-foto" src="${esc(o.foto)}" alt="">` : ""}<div><b>${esc(o.nome)}</b><div class="sec-txt">${esc(o.grupo)} · + ${brl(o.preco)} · ${o.status === "AVAILABLE" ? "Ativo" : "Pausado"}${o.tem_foto ? " · com foto" : ""}</div></div>
      <button class="sec" data-editar-op>Editar</button></div>`).join("") : '<p class="nota">Este item não tem complementos.</p>'}
      <div data-grupos></div><button type="button" class="sec" data-add-grupo>+ Grupo de complementos</button>
      <button class="hidden" id="fc-grupo-salvar">Criar grupo no iFood</button></fieldset>
    <p class="erro hidden" data-erro role="alert"></p><div class="acoes"><button class="sec" data-fechar>Fechar</button></div>`);
  $(".modal").classList.add("modal-largo");
  $("#fc-foto-salvar").addEventListener("click", async (e) => {
    const arq = $("#fc-foto").files[0];
    if (!arq) return erroModal("Escolha a nova foto primeiro.");
    const b = e.currentTarget; b.disabled = true; b.textContent = "Enviando…";
    try {
      const f = await subirFoto(lojaId, arq);
      await api(`/api/itens/${item.id}`, { method: "PATCH", body: { imagem: f.imagem } });
      fecharModal(); toast(`${item.nome}: foto trocada no iFood.`); render({ manter: true });
    } catch (err) { erroModal(err.message); b.disabled = false; b.textContent = "Trocar foto no iFood"; }
  });
  $$("[data-editar-op]").forEach((b) => b.addEventListener("click", () => editarOpcao(item, opcoes.find((o) => o.id === b.closest("[data-op]").dataset.op))));
  const f = $(".modal");
  ligarGrupos(f);
  f.addEventListener("click", (e) => { if (e.target.closest("[data-add-grupo]")) { $("#fc-grupo-salvar").classList.remove("hidden"); e.target.closest("[data-add-grupo]").classList.add("hidden"); } });
  $("#fc-grupo-salvar").addEventListener("click", async (e) => {
    const g = lerGrupos(f)[0];
    if (!g) return erroModal("Preencha o grupo de complementos.");
    const problema = validarItemTela({ nome: "x", descricao: "", preco: 1, complementos: [g] });
    if (problema) return erroModal(problema);
    const b = e.currentTarget; b.disabled = true;
    try {
      for (const o of g.opcoes) {
        if (o._arquivo) { b.textContent = `Enviando foto de ${o.nome}…`; o.imagem = (await subirFoto(lojaId, o._arquivo)).imagem; }
        delete o._arquivo;
      }
      b.textContent = "Criando no iFood…";
      const novo = await api(`/api/itens/${item.id}/grupos`, { method: "POST", body: g });
      estado.itensCardapio.set(String(item.id), novo);
      fecharModal(); toast(`Grupo “${g.nome}” criado no iFood com ${plural(g.opcoes.length, "complemento", "complementos")}.`); render({ manter: true });
    } catch (err) { erroModal(err.message); b.disabled = false; b.textContent = "Criar grupo no iFood"; }
  });
}

function editarOpcao(item, o) {
  const lojaId = estado.lojaCardapio;
  modal(`<h2>Editar complemento · ${esc(o.nome)}</h2><p class="nota">${esc(item.nome)} · grupo ${esc(o.grupo)}</p>
    <label>Nome<input id="op-nome" maxlength="100" value="${esc(o.nome)}"></label>${contador("op-nome", 100)}
    <div class="linha-dupla"><label>Preço adicional<span class="campo-preco"><span>+ R$</span><input id="op-preco" type="number" step="0.01" min="0" inputmode="decimal" value="${Number(o.preco).toFixed(2)}"></span></label>
      <label>Situação<select id="op-status"><option value="AVAILABLE" ${o.status === "AVAILABLE" ? "selected" : ""}>Ativo</option><option value="UNAVAILABLE" ${o.status !== "AVAILABLE" ? "selected" : ""}>Pausado</option></select></label></div>
    <label>Nova foto <span class="nota">(opcional)</span><input type="file" id="op-foto" accept="image/jpeg,image/png"></label>
    <p class="nota">Nome e foto vão pelo item inteiro, sem mexer no resto. Preço e situação vão pelas chamadas próprias de complemento do iFood.</p>
    <p class="erro hidden" data-erro role="alert"></p><div class="acoes"><button class="sec" data-fechar>Cancelar</button><button id="op-salvar">Salvar no iFood</button></div>`);
  ligarContadores($(".modal"));
  $("#op-salvar").addEventListener("click", async (e) => {
    const nome = $("#op-nome").value.trim(), preco = Number($("#op-preco").value), st = $("#op-status").value, arq = $("#op-foto").files[0];
    if (!nome) return erroModal("O nome não pode ficar vazio.");
    if (!(preco >= 0)) return erroModal("Informe um preço igual ou maior que zero.");
    const corpo = {};
    if (nome !== o.nome) corpo.nome = nome;
    if (Math.abs(preco - Number(o.preco)) >= 0.005) corpo.preco = preco;
    if (st !== o.status) corpo.status = st;
    const b = e.currentTarget; b.disabled = true;
    try {
      if (arq) { b.textContent = "Enviando foto…"; corpo.imagem = (await subirFoto(lojaId, arq)).imagem; }
      if (!Object.keys(corpo).length) { fecharModal(); return; }
      b.textContent = "Salvando…";
      const novo = await api(`/api/itens/${item.id}/opcoes/${encodeURIComponent(o.id)}`, { method: "PATCH", body: corpo });
      estado.itensCardapio.set(String(item.id), novo);
      fecharModal(); toast(`Complemento ${nome} salvo no iFood.`); render({ manter: true });
    } catch (err) { erroModal(err.message); b.disabled = false; b.textContent = "Salvar no iFood"; }
  });
}

function novaCategoria(lojaId) {
  modal(`<h2>Nova categoria</h2><label>Nome da categoria<input id="cat-nome" maxlength="100" placeholder="Ex.: Lanches, Bebidas, Sobremesas"></label>${contador("cat-nome", 100)}
    <p class="erro hidden" data-erro role="alert"></p><div class="acoes"><button class="sec" data-fechar>Cancelar</button><button id="cat-salvar">Criar no iFood</button></div>`);
  const f = $(".modal");
  ligarContadores(f);
  $("#cat-salvar").addEventListener("click", async (e) => {
    const nome = $("#cat-nome").value.trim();
    if (!nome) return erroModal("Preencha o nome da categoria.");
    e.currentTarget.disabled = true;
    try { await api(`/api/lojas/${lojaId}/categorias`, { method: "POST", body: { nome } }); fecharModal(); toast(`Categoria “${nome}” criada no iFood. Agora adicione itens nela.`); render({ manter: true }); }
    catch (err) { erroModal(err.message); e.currentTarget.disabled = false; }
  });
}

function novoItem(lojaId, categorias, categoriaId) {
  if (!categorias.length) return novaCategoria(lojaId);
  // Sem categoria escolhida, vem marcada a criada por último (a que a pessoa acabou de criar).
  categoriaId = categoriaId || Math.max(...categorias.map((c) => c.id));
  modal(`<h2>Novo item</h2>
    <label>Categoria<select id="it-cat">${categorias.map((c) => `<option value="${c.id}" ${String(c.id) === String(categoriaId) ? "selected" : ""}>${esc(c.nome)}</option>`).join("")}</select></label>
    <label>Nome<input id="it-nome" maxlength="100" placeholder="Ex.: X-Burger da casa"></label>${contador("it-nome", 100)}
    <label>Descrição<textarea id="it-desc" maxlength="500" style="min-height:80px" placeholder="O que vem no item"></textarea></label>${contador("it-desc", 500)}
    <div class="linha-dupla"><label>Preço na entrega<span class="campo-preco"><span>R$</span><input id="it-preco" type="number" step="0.01" min="0.01" inputmode="decimal"></span></label>
      <label><span>Código do PDV ${dica("Opcional. Se a loja usa sistema de caixa, coloque o código do produto lá. Em branco, o Locus Hub cria um.")}</span><input id="it-cod" maxlength="50" placeholder="automático"></label></div>
    <label>Foto do item <span class="nota">(JPG ou PNG, até 5 MB)</span><input type="file" id="it-foto" accept="image/jpeg,image/png"></label>
    <fieldset class="bloco-form"><legend>Complementos ${dica("Grupos de escolha, como tamanho, bebida ou adicionais. Cada grupo tem um mínimo (obrigatório) e um máximo de escolhas.")}</legend><div data-grupos></div><button type="button" class="sec" data-add-grupo>+ Grupo de complementos</button></fieldset>
    ${htmlCanais(null)}${htmlHorarios(null)}
    <p class="erro hidden" data-erro role="alert"></p>
    <div class="acoes"><button class="sec" data-fechar>Cancelar</button><button id="it-salvar">Criar no iFood</button></div>`);
  const f = $(".modal");
  f.classList.add("modal-largo");
  ligarContadores(f); ligarGrupos(f); ligarHorarios(f);
  $("#it-salvar").addEventListener("click", async (e) => {
    const d = {
      categoria_id: Number($("#it-cat").value), nome: $("#it-nome").value.trim(), descricao: $("#it-desc").value.trim(),
      preco: Number($("#it-preco").value), codigo: $("#it-cod").value.trim() || null,
      complementos: lerGrupos(f), canais: lerCanais(f), horarios: lerHorarios(f),
    };
    const problema = validarItemTela(d);
    if (problema) return erroModal(problema);
    const b = e.currentTarget;
    b.disabled = true;
    try {
      const fotoItem = $("#it-foto").files[0];
      if (fotoItem) { b.textContent = "Enviando foto…"; d.imagem = (await subirFoto(lojaId, fotoItem)).imagem; }
      for (const g of d.complementos) for (const o of g.opcoes) {
        if (o._arquivo) { b.textContent = `Enviando foto de ${o.nome}…`; o.imagem = (await subirFoto(lojaId, o._arquivo)).imagem; }
        delete o._arquivo;
      }
      b.textContent = "Criando no iFood…";
      const it = await api(`/api/lojas/${lojaId}/itens`, { method: "POST", body: d }); fecharModal(); toast(`${it.nome} criado no iFood e já está no cardápio.`); render({ manter: true });
    } catch (err) { erroModal(err.message); b.disabled = false; b.textContent = "Criar no iFood"; }
  });
}

function canaisItem(item) {
  modal(`<h2>Canais e horário · ${esc(item.nome)}</h2><p class="nota">Preço na entrega: <b>${brl(item.preco)}</b>. Complementos e o resto do item continuam como estão.</p>
    ${htmlCanais(item)}${htmlHorarios(item.horarios)}
    <p class="erro hidden" data-erro role="alert"></p><div class="acoes"><button class="sec" data-fechar>Cancelar</button><button id="cn-salvar">Salvar no iFood</button></div>`);
  const f = $(".modal");
  f.classList.add("modal-largo");
  ligarHorarios(f);
  const horAntes = JSON.stringify(item.horarios || []);
  $("#cn-salvar").addEventListener("click", async (e) => {
    const canais = lerCanais(f), horarios = lerHorarios(f);
    for (const c of canais) if (c.preco != null && !(c.preco > 0)) return erroModal("O preço de cada canal precisa ser maior que zero.");
    const problema = validarItemTela({ nome: "x", descricao: "", preco: 1, complementos: [], horarios });
    if (problema) return erroModal(problema);
    e.currentTarget.disabled = true;
    try {
      await api(`/api/itens/${item.id}/canais`, { method: "PUT", body: { canais, horarios: JSON.stringify(horarios) === horAntes ? null : horarios } });
      fecharModal(); toast(`${item.nome}: canais e horário salvos no iFood.`); render({ manter: true });
    } catch (err) { erroModal(err.message); e.currentTarget.disabled = false; }
  });
}

function linhaItem(i, editavel) {
  const meta = [i.complementos.length ? plural(i.complementos.length, "grupo de complementos", "grupos de complementos") : "", i.canais.length ? `preço próprio em: ${i.canais.map((c) => CANAL[c] || c.toLowerCase()).join(", ")}` : ""].filter(Boolean).join(" · ");
  const ativo = i.status === "AVAILABLE";
  return `<div class="item ${ativo ? "" : "pausado"}" data-item="${i.id}">
    <div>${editavel ? `<input type="checkbox" data-sel style="width:auto" aria-label="Selecionar ${esc(i.nome)}">` : ""}${i.foto ? `<img class="mini-foto" src="${esc(i.foto)}" alt="" loading="lazy">` : i.tem_foto ? '<span class="mini-foto sem" title="Foto enviada ao iFood">foto</span>' : ""}</div>
    <div>${editavel ? `<button class="nome link" data-editar title="Editar nome e descrição">${esc(i.nome)}</button>` : `<div class="nome">${esc(i.nome)}</div>`}<span class="pill neutro semponto so-pausado">Pausado</span><div class="meta desc">${esc(i.descricao)}</div>${meta || i.horarios?.length ? `<div class="meta">${esc(meta)}${i.horarios?.length ? `${meta ? " · " : ""}vende só em alguns horários` : ""}</div>` : ""}${editavel ? `<button class="link meta" data-canais>Canais e horário</button> <button class="link meta" data-fotos>Foto e complementos</button>` : ""}</div>
    <div>${editavel ? `<span class="campo-preco"><span>R$</span><input class="preco" type="number" inputmode="decimal" step="0.01" min="0.01" value="${i.preco.toFixed(2)}" data-preco aria-label="Preço de ${esc(i.nome)}"></span>` : `<div class="num">${brl(i.preco)}</div>`}</div>
    <div>${editavel ? `<button class="sec" data-status style="width:100%">${ativo ? "Pausar" : "Reativar"}</button>` : `<span class="pill ${ativo ? "ok" : "neutro"}">${ativo ? "À venda" : "Pausado"}</span>`}</div></div>`;
}

function ligarItens(el) {
  const patch = async (linha, corpo, desfazer, sucesso) => {
    try { await api(`/api/itens/${linha.dataset.item}`, { method: "PATCH", body: corpo }); sucesso?.(); return true; }
    catch (e) { desfazer(); toast(`${e.message} Nada foi alterado.`, true); return false; }
  };
  $$("[data-item]", el).forEach((linha) => {
    const preco = $("[data-preco]", linha);
    const nomeItem = () => $(".nome", linha).textContent;
    const salvarPreco = async (v, anterior) => {
      preco.value = Number(v).toFixed(2);
      if (await patch(linha, { preco: Number(v) }, () => (preco.value = anterior), () => toast(`${nomeItem()}: preço agora é ${brl(Number(v))}.`, { acao: { rotulo: "Desfazer", fn: () => salvarPreco(anterior, preco.value) } }))) preco.defaultValue = preco.value;
    };
    preco?.addEventListener("change", () => {
      const anterior = preco.defaultValue, v = Number(preco.value), a = Number(anterior);
      if (!(v > 0)) { preco.value = anterior; return toast("Informe um preço maior que zero.", true); }
      if (Math.abs(v - a) < 0.005) return;
      // Erro de digitação em preço custa caro: mudança grande pede confirmação.
      if (Math.abs(v - a) / a >= 0.3) {
        modal(`<h2>Confirmar o novo preço?</h2><p>${esc(nomeItem())} vai de <b>${brl(a)}</b> para <b>${brl(v)}</b> (${v > a ? "+" : "−"}${pct(Math.abs(v - a) / a, 0)}). A mudança vale na hora no iFood.</p>
          <div class="acoes"><button class="sec" data-fechar>Cancelar</button><button id="conf-preco">Confirmar ${brl(v)}</button></div>`, () => { if (!modal._ok) preco.value = anterior; modal._ok = false; });
        $("#conf-preco").addEventListener("click", () => { modal._ok = true; fecharModal(); salvarPreco(v, anterior); });
        $("#conf-preco").focus();
      } else salvarPreco(v, anterior);
    });
    $("[data-status]", linha)?.addEventListener("click", async (ev) => {
      const b = ev.currentTarget;
      const mudar = async (pausar) => {
        const aplicar = (p) => { linha.classList.toggle("pausado", p); b.textContent = p ? "Reativar" : "Pausar"; };
        aplicar(pausar); // otimista: muda já; volta se o iFood recusar
        await patch(linha, { status: pausar ? "UNAVAILABLE" : "AVAILABLE" }, () => aplicar(!pausar), () => toast(`${nomeItem()} ${pausar ? "pausado: saiu do cardápio no iFood" : "reativado: voltou ao cardápio no iFood"}.`, { acao: { rotulo: "Desfazer", fn: () => mudar(!pausar) } }));
      };
      mudar(b.textContent === "Pausar");
    });
    $("[data-editar]", linha)?.addEventListener("click", () => {
      const nome = nomeItem();
      const desc = $(".desc", linha).textContent;
      modal(`<h2>Editar item</h2><label>Nome<input id="ed-nome" maxlength="100" value="${esc(nome)}"></label><label>Descrição<textarea id="ed-desc" maxlength="500">${esc(desc)}</textarea></label>
        <p class="nota">Complementos e preços por canal continuam como estão.</p><div class="acoes"><button class="sec" data-fechar>Cancelar</button><button id="ed-salvar">Salvar no iFood</button></div>`);
      $("#ed-nome").focus();
      $("#ed-salvar").addEventListener("click", async () => {
        const n = $("#ed-nome").value.trim(), d = $("#ed-desc").value.trim();
        if (!n) return toast("O nome não pode ficar vazio.", true);
        fecharModal();
        if (n === nome && d === desc) return;
        $(".nome", linha).textContent = n;
        $(".desc", linha).textContent = d;
        await patch(linha, { nome: n, descricao: d }, () => { $(".nome", linha).textContent = nome; $(".desc", linha).textContent = desc; }, () => toast("Texto salvo no iFood."));
      });
    });
  });

  const barra = $("#lote", el);
  const marcados = () => $$("[data-sel]:checked", el).map((c) => c.closest("[data-item]"));
  const selecionados = () => marcados().map((l) => Number(l.dataset.item));
  const atualizarBarra = () => {
    const n = selecionados().length;
    barra.classList.toggle("hidden", !n);
    $("#lote-n", el).textContent = `${n} ${n === 1 ? "item selecionado" : "itens selecionados"}`;
  };
  $$("[data-sel]", el).forEach((c) => c.addEventListener("change", atualizarBarra));
  $$("[data-sel-cat]", el).forEach((b) => b.addEventListener("click", () => {
    const cs = $$("[data-item]:not(.hidden) [data-sel]", b.closest(".cat")), todos = cs.every((c) => c.checked);
    cs.forEach((c) => (c.checked = !todos));
    atualizarBarra();
  }));
  $("#lote-limpar", el)?.addEventListener("click", () => { $$("[data-sel]", el).forEach((c) => (c.checked = false)); atualizarBarra(); });
  const resultadoLote = (r) => {
    if (r.falhas.length) toast(`${plural(r.atualizados, "item atualizado", "itens atualizados")}, mas o iFood recusou parte: ${r.falhas[0].erro}`, true);
    else toast(`${plural(r.atualizados, "item atualizado", "itens atualizados")} no iFood.`);
    render({ manter: true });
  };
  barra?.querySelectorAll("[data-lote]").forEach((b) => b.addEventListener("click", async () => {
    try { resultadoLote(await api("/api/itens/lote/status", { method: "PATCH", body: { item_ids: selecionados(), status: b.dataset.lote } })); }
    catch (e) { toast(e.message, true); }
  }));
  $("#lote-aplicar-preco", el)?.addEventListener("click", () => {
    const p = Number($("#lote-pct", el).value);
    if (!p || p <= -90 || p > 200) return toast("Informe o percentual de reajuste. Ex.: 5 para subir 5%, -10 para baixar 10%.", true);
    const itens = marcados().map((l) => { const a = Number($("[data-preco]", l).defaultValue); return { item_id: Number(l.dataset.item), nome: $(".nome", l).textContent, de: a, preco: Math.max(0.01, Math.round(a * (1 + p / 100) * 100) / 100) }; });
    modal(`<h2>${p > 0 ? "Subir" : "Baixar"} ${pct(Math.abs(p) / 100)} em ${plural(itens.length, "item", "itens")}?</h2>
      <div class="previa">${itens.slice(0, 8).map((i) => `<div><span>${esc(i.nome)}</span><span>${brl(i.de)} → <b>${brl(i.preco)}</b></span></div>`).join("")}${itens.length > 8 ? `<div class="nota">e mais ${itens.length - 8}</div>` : ""}</div>
      <p class="nota">Os novos preços valem na hora no iFood.</p><div class="acoes"><button class="sec" data-fechar>Cancelar</button><button id="conf-lote">Aplicar reajuste</button></div>`);
    $("#conf-lote").addEventListener("click", async (e) => {
      e.currentTarget.disabled = true;
      try { const r = await api("/api/itens/lote/preco", { method: "PATCH", body: { itens: itens.map(({ item_id, preco }) => ({ item_id, preco })) } }); fecharModal(); resultadoLote(r); }
      catch (err) { fecharModal(); toast(err.message, true); }
    });
  });
}

// ---------- modal ----------
function modal(html, aoFechar) {
  fecharModal();
  const f = document.createElement("div");
  f.className = "modal-fundo";
  f.innerHTML = `<div class="modal" role="dialog" aria-modal="true">${html}</div>`;
  f._aoFechar = aoFechar;
  f._foco = document.activeElement;
  f.addEventListener("mousedown", (e) => { f._fora = e.target === f; });
  f.addEventListener("click", (e) => { if ((e.target === f && f._fora) || e.target.closest("[data-fechar]")) fecharModal(); });
  document.body.appendChild(f);
  ($("h2", f) || f).setAttribute("tabindex", "-1");
  $("input,textarea,select,button:not([data-fechar])", f)?.focus();
}
function fecharModal() {
  const f = $(".modal-fundo");
  if (!f) return;
  f.remove();
  f._aoFechar?.();
  f._foco?.focus?.();
}

// ---------- ajuda, boas-vindas e conta ----------
function ajuda() {
  const p = estado.usuario.papel;
  modal(`<h2>Como ler o Locus Hub</h2>
    <div class="ajuda">
      <h3>As cores</h3>
      <p><span class="pill critico">Crítico</span> A loja está perdendo venda agora: suspensa pelo iFood, repasse bloqueado, sistema de pedidos desligado, queda de 15% ou mais, ou mais de 10% de cancelamento.</p>
      <p><span class="pill atencao">Atenção</span> Merece uma conversa nesta semana: queda entre 8% e 15%, cancelamento acima de 5%, nota abaixo de 4,3 ou loja pausada.</p>
      <p><span class="pill ok">Tudo certo</span> Nada fora do normal. Loja fechada fora do horário dela conta como tudo certo.</p>
      <h3>O que é "queda"</h3>
      <p>Cada loja é comparada com ela mesma: as vendas dos últimos 7 dias contra a média das 12 semanas anteriores. Só vira alerta quando a diferença é maior que a oscilação normal daquela loja.</p>
      <h3>A fila de trabalho</h3>
      <p><b>A fazer</b>: lojas com pendência e ninguém cuidando. <b>Assumir</b> avisa a equipe que a loja está com você. <b>Anotar</b> registra o que foi combinado. <b>Concluir</b> encerra o atendimento; se o problema continuar, a loja volta para A fazer.</p>
      <h3>De onde vêm os números</h3>
      <p>Do iFood, fechados até ontem. ${estado.usuario.demonstracao ? "<b>Hoje o painel está em demonstração</b>: lojas e números são fictícios até o iFood liberar a integração." : ""}</p>
      <h3>O seu acesso</h3>
      <p>${{ admin: "Administrador: você vê e edita a empresa toda e cuida da equipe.", gestor: "Gestor de carteira: você vê e edita só as suas lojas.", leitura: `Leitura: você acompanha a carteira de ${esc(estado.usuario.carteira_de || "um gestor")}, sem alterar nada.` }[p]}</p>
      <p class="nota">Atalho: aperte / para buscar uma loja de qualquer tela.</p>
    </div><div class="acoes"><button data-fechar>Entendi</button></div>`);
}

function boasVindas() {
  const chave = `lh_visto_${estado.usuario.id}`;
  if (localStorage.getItem(chave)) return;
  localStorage.setItem(chave, "1");
  const p = estado.usuario.papel;
  const passos = p === "leitura" ? [
    ["Início", "Mostra as lojas da carteira que precisam de atenção, com o motivo de cada uma."],
    ["Cores", "Vermelho é urgente, amarelo merece uma conversa na semana, verde está tudo certo."],
    ["Seu acesso", "É de leitura: você vê tudo da carteira, sem alterar nada."],
  ] : [
    ["Comece pelo Início", "As lojas que precisam de você aparecem da mais urgente para a menos, com o motivo e o que fazer."],
    ["Assuma, anote, conclua", "Clique em Assumir para a equipe saber que a loja está com você. Anote o que combinou e conclua quando resolver."],
    ["Tudo a um clique", "WhatsApp do responsável com mensagem pronta, cardápio e histórico ficam dentro de cada loja."],
    ...(p === "admin" ? [["Empresa e equipe", "Em Visão da empresa você compara os gestores. Em Equipe, cria e ajusta os acessos."]] : []),
  ];
  modal(`<h2>Bem-vindo ao Locus Hub, ${esc(primeiroNome(estado.usuario.nome))}</h2>
    <ol class="boas-vindas">${passos.map(([t, d]) => `<li><b>${t}</b><span>${d}</span></li>`).join("")}</ol>
    <p class="nota">Para rever isto depois, clique no ? no topo da tela.</p><div class="acoes"><button data-fechar>Começar</button></div>`);
}

function conta() {
  const u = estado.usuario;
  modal(`<h2>Minha conta</h2><dl class="dl"><dt>Nome</dt><dd>${esc(u.nome)}</dd><dt>E-mail</dt><dd>${esc(u.email)}</dd><dt>Acesso</dt><dd>${esc(PAPEL[u.papel])}${u.carteira_de ? `, carteira de ${esc(u.carteira_de)}` : ""}</dd></dl>
    <form id="f-senha" class="grade"><h3 style="margin:8px 0 0">Trocar a senha</h3>
      <label>Senha atual<input name="atual" type="password" autocomplete="current-password" required></label>
      <label>Nova senha<input name="nova" type="password" autocomplete="new-password" minlength="8" required placeholder="Mínimo de 8 caracteres"></label>
      <label>Repita a nova senha<input name="nova2" type="password" autocomplete="new-password" minlength="8" required></label>
      <p class="erro" id="senha-erro" role="alert"></p>
      <div class="acoes"><button type="button" class="sec" id="sair-conta">Sair do Locus Hub</button><button type="button" class="sec" data-fechar>Fechar</button><button>Trocar a senha</button></div></form>`);
  $("#sair-conta").addEventListener("click", () => { fecharModal(); sair(); });
  $("#f-senha").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const f = ev.target, erro = $("#senha-erro");
    if (f.nova.value.trim() !== f.nova2.value.trim()) { erro.textContent = "As duas senhas novas não são iguais."; return; }
    try { await api("/api/auth/senha", { method: "POST", body: { atual: f.atual.value, nova: f.nova.value } }); fecharModal(); toast("Senha trocada. Use a nova no próximo acesso."); }
    catch (e) { erro.textContent = e.message; }
  });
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
// ---------- vendas no iFood (módulo BI) ----------
const ROTULOS_VENDAS = {
  salesChannel: { titulo: "Por canal de venda", dica: "Onde o cliente fez o pedido.", v: { IFOOD: "App do iFood", DIGITAL_CATALOG: "Cardápio digital", POS: "Balcão (PDV)" } },
  paymentMethod: { titulo: "Por forma de pagamento", v: { CREDIT: "Crédito", DEBIT: "Débito", PIX: "Pix", CASH: "Dinheiro", MEAL_VOUCHER: "Vale-refeição", FOOD_VOUCHER: "Vale-alimentação", DIGITAL_WALLET: "Carteira digital", VOUCHER: "Vale", OTHER: "Outros" } },
  deliveredBy: { titulo: "Por quem entrega", v: { IFOOD_DELIVERY: "Entregador do iFood", MERCHANT_DELIVERY: "Entrega própria", DINE_IN: "Consumo no local", TAKEOUT: "Retirada" } },
  orderStatus: { titulo: "Por situação do pedido", v: { CONCLUDED: "Concluídos", CANCELLED: "Cancelados" } },
  dayOfWeek: { titulo: "Por dia da semana", ordem: "chave", v: { 1: "Segunda", 2: "Terça", 3: "Quarta", 4: "Quinta", 5: "Sexta", 6: "Sábado", 7: "Domingo" } },
  orderCreationHour: { titulo: "Por hora do pedido", ordem: "chave", fmt: (k) => `${String(k).padStart(2, "0")}h` },
};
const isoLocal = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const diasAtras = (n) => { const d = new Date(); d.setDate(d.getDate() - n); return isoLocal(d); };

function barrasDist(campo, mapa) {
  const cfg = ROTULOS_VENDAS[campo];
  let pares = Object.entries(mapa || {});
  if (!pares.length) return `<div class="cartao"><h2>${cfg.titulo}</h2>${vazio("Sem pedidos no período")}</div>`;
  pares = cfg.ordem === "chave" ? pares.sort((a, b) => Number(a[0]) - Number(b[0])) : pares.sort((a, b) => b[1] - a[1]);
  const total = pares.reduce((s, [, v]) => s + v, 0), max = Math.max(...pares.map(([, v]) => v));
  return `<div class="cartao"><h2>${cfg.titulo}${cfg.dica ? dica(cfg.dica) : ""}</h2><ul class="dist">${pares.map(([k, v]) =>
    `<li><span class="dist-rot">${esc(cfg.fmt ? cfg.fmt(k) : cfg.v?.[k] || k)}</span><span class="dist-barra"><i style="width:${max ? (v / max) * 100 : 0}%"></i></span><span class="dist-num">${int(v)} <span class="sec-txt">${pct(total ? v / total : 0, 0)}</span></span></li>`).join("")}</ul></div>`;
}

function painelVendas(d) {
  const c = (rot, val, sub, ajuda) => `<div class="cartao kpi"><div class="rotulo">${rot}${ajuda ? dica(ajuda) : ""}</div><div class="valor">${val}</div><span class="var">${sub}</span></div>`;
  const dist = d.distribuicoes || {};
  return `<div class="alerta info"><strong>Números do iFood de ${dataBr(d.periodo.inicio)} a ${dataBr(d.periodo.fim)}</strong>
      <span>O iFood fecha as vendas do dia anterior até as 9h: aqui os dados vão até ontem, nunca o dia de hoje. ${d.demonstracao ? "<b>Demonstração:</b> enquanto a integração não é liberada, os números são fictícios." : ""}</span></div>
    <div class="grade g4 mt">
      ${c("Faturamento", brl(d.faturamento), `${brl(d.faturamento_sem_entrega)} sem a taxa de entrega`, "Valor bruto dos pedidos concluídos (produtos + taxa de entrega paga pelo cliente), descontados taxa de serviço e subsídios da loja. Sem entrega: só os produtos.")}
      ${c("Pedidos concluídos", int(d.pedidos), `${int(d.pedidos + d.cancelados)} pedidos no total`)}
      ${c("Ticket médio", d.ticket_medio == null ? "–" : brl(d.ticket_medio), "faturamento ÷ pedidos concluídos", "Quanto cada pedido concluído vale em média.")}
      ${c("Cancelados", int(d.cancelados), `${brl(d.valor_cancelado)} em pedidos cancelados`)}
      ${c("Taxa de cancelamento", pct(d.taxa_cancelamento), "cancelados ÷ todos os pedidos", "De cada 100 pedidos, quantos foram cancelados.")}
    </div>
    <div class="grade g2 mt">${["orderStatus", "salesChannel", "paymentMethod", "deliveredBy", "dayOfWeek", "orderCreationHour"].map((k) => barrasDist(k, dist[k])).join("")}</div>
    <p class="nota">Os números são sempre somados por loja e por dia: o iFood não mostra pedido por pedido nesta consulta. Distribuições contam os pedidos concluídos, exceto a de situação. Consultado em ${dataHora(d.consultado_em)}.</p>`;
}

function seletorPeriodo(inicio, fim) {
  const ontem = diasAtras(1);
  return `<form class="filtros" id="form-periodo">
    ${[7, 30, 90].map((n) => `<button type="button" class="sec ${fim === ontem && inicio === diasAtras(n) ? "ativo" : ""}" data-rapido="${n}">${n} dias</button>`).join("")}
    <label class="nota">De <input type="date" name="inicio" value="${inicio}" max="${ontem}" required></label>
    <label class="nota">até <input type="date" name="fim" value="${fim}" max="${ontem}" required></label>
    <button type="submit">Ver</button></form>`;
}

function ligarPeriodo(el, aplicar) {
  const f = $("#form-periodo", el);
  f.addEventListener("submit", (e) => {
    e.preventDefault();
    const ini = f.inicio.value, fim = f.fim.value;
    if (ini > fim) { toast("A data de início precisa ser antes da data de fim.", true); return; }
    aplicar(ini, fim);
  });
  $$("[data-rapido]", f).forEach((b) => b.addEventListener("click", () => aplicar(diasAtras(Number(b.dataset.rapido)), diasAtras(1))));
}

Object.assign(TELAS, {
  async vendas(el, lojaId) {
    const lojas = await carregarLojas();
    const ultima = localStorage.getItem("lh_vendas");
    lojaId = lojaId || (lojas.some((l) => String(l.id) === ultima) ? ultima : lojas[0]?.id);
    if (!lojaId) { el.innerHTML = `<h1>Vendas no iFood</h1><div class="cartao mt">${vazio("Nenhuma loja na sua carteira")}</div>`; return; }
    localStorage.setItem("lh_vendas", lojaId);
    const q = query();
    const fim = q.get("fim") || diasAtras(1), inicio = q.get("inicio") || diasAtras(7);
    const loja = lojas.find((l) => String(l.id) === String(lojaId));
    definirMigalha(["Vendas no iFood", loja?.nome || ""], "#/vendas");
    el.innerHTML = `<div class="cabeca"><div><h1>Vendas no iFood</h1><p class="sub">${loja ? linkLoja(loja.id, loja.nome) : ""} · números oficiais do iFood, até ontem</p></div>
      <div class="filtros"><select id="sel-loja" aria-label="Trocar de loja">${lojas.map((l) => `<option value="${l.id}" ${String(l.id) === String(lojaId) ? "selected" : ""}>${esc(l.nome)} · ${esc(l.cidade)}</option>`).join("")}</select></div></div>
      ${seletorPeriodo(inicio, fim)}<div id="vendas-corpo" class="mt">${esqueleto()}</div>`;
    const ir = (i, f) => (location.hash = `#/vendas/${lojaId}?inicio=${i}&fim=${f}`);
    $("#sel-loja", el).addEventListener("change", (e) => (location.hash = `#/vendas/${e.target.value}?inicio=${inicio}&fim=${fim}`));
    ligarPeriodo(el, ir);
    const corpo = $("#vendas-corpo", el);
    try {
      corpo.innerHTML = painelVendas(await api(`/api/lojas/${lojaId}/vendas?inicio=${inicio}&fim=${fim}`));
    } catch (e) {
      corpo.innerHTML = `<div class="cartao">${vazio("Não foi possível buscar as vendas no iFood", e.message)}<div class="acoes" style="justify-content:center"><button data-tentar>Tentar de novo</button></div></div>`;
      $("[data-tentar]", corpo).addEventListener("click", () => { cache.clear(); render({ manter: true }); });
    }
  },

  async homologacao(el) {
    const q = query();
    const fim = q.get("fim") || diasAtras(1), inicio = q.get("inicio") || diasAtras(7);
    const mid = q.get("loja") || localStorage.getItem("lh_loja_teste") || "";
    el.innerHTML = `<div class="cabeca"><div><h1>Homologação do iFood</h1><p class="sub">Conferência para o formulário de homologação do módulo de vendas (BI)</p></div></div>
      <div class="cartao"><h2>Como usar</h2><ol class="passos">
        <li>No iFood Developer, abra <b>Homologação › Nova homologação</b> e escolha o app de produção do BI e a loja de teste.</li>
        <li>Aqui, cole o código da loja de teste (merchant ID), escolha o mesmo período e clique em <b>Ver</b>.</li>
        <li>Copie cada número abaixo para o campo de mesmo nome no formulário do iFood.</li></ol>
        <form class="filtros mt" id="form-teste"><label style="flex:1;min-width:260px;display:grid;gap:6px">Código da loja de teste (merchant ID)<input name="mid" value="${esc(mid)}" placeholder="ex.: a1b5e972-a5e3-4d22-a15d-0e8ff3083b41" required></label></form>
        ${seletorPeriodo(inicio, fim)}</div>
      <div class="cartao mt faixa-video"><div><h2>Para os vídeos da homologação</h2><p class="nota">O iFood pede data, hora e o client_id do app de teste à vista em cada vídeo. Deixe esta faixa aparecendo no começo da gravação.</p></div>
        <div class="relogio-hom"><b id="hom-relogio"></b><span>client_id: <b id="hom-client">carregando…</b></span><span id="hom-modo" class="sec-txt"></span></div></div>
      <div class="cartao mt"><h2>Cardápio da loja de teste</h2><p class="nota">Para gravar os vídeos do Catálogo, coloque a loja de teste no painel. Ela entra conectada, com o cardápio puxado do iFood, e aparece em Cardápio como qualquer outra loja.</p>
        <div class="acoes" style="justify-content:flex-start"><button class="sec" id="btn-loja-teste">Colocar a loja de teste no painel</button></div></div>
      <div class="cartao mt"><h2>Lojas que autorizaram a Locus no iFood</h2><p class="nota">Lista que o iFood devolve para o nosso app (módulo Merchant). Pausas e horários ficam na página de cada loja.</p>
        <div class="acoes" style="justify-content:flex-start"><button class="sec" id="btn-lojas-ifood">Consultar no iFood</button></div><div id="lojas-ifood"></div></div>
      <div id="hom-corpo" class="mt"></div>`;
    const ir = (i, f) => {
      const m = $("#form-teste", el).mid.value.trim();
      if (!m) { toast("Cole o código da loja de teste.", true); return; }
      localStorage.setItem("lh_loja_teste", m);
      location.hash = `#/homologacao?loja=${encodeURIComponent(m)}&inicio=${i}&fim=${f}`;
    };
    $("#form-teste", el).addEventListener("submit", (e) => { e.preventDefault(); ir(inicio, fim); });
    $("#btn-loja-teste", el).addEventListener("click", async (e) => {
      const m = $("#form-teste", el).mid.value.trim();
      if (!m) { toast("Cole o código da loja de teste.", true); return; }
      e.currentTarget.disabled = true;
      try {
        const r = await api("/api/homologacao/loja-teste", { method: "POST", body: { merchant_id: m } });
        estado.lojas = null; cache.clear();
        toast(r.aviso ? `Loja no painel, mas o cardápio não veio: ${r.aviso}` : "Loja de teste no painel, com o cardápio do iFood.", { erro: !!r.aviso, acao: { rotulo: "Abrir cardápio", fn: () => (location.hash = `#/cardapio/${r.loja_id}`) } });
      } catch (err) { toast(err.message, true); }
      bt.disabled = false;
    });
    const tic = () => { const r = $("#hom-relogio"); if (!r) return clearInterval(TELAS.homologacao._rel); r.textContent = new Date().toLocaleString("pt-BR", { dateStyle: "full", timeStyle: "medium" }); };
    clearInterval(TELAS.homologacao._rel); tic(); TELAS.homologacao._rel = setInterval(tic, 1000);
    api("/api/homologacao/app", { semCache: true }).then((a) => {
      $("#hom-client", el).textContent = a.client_id || "não configurado";
      $("#hom-modo", el).textContent = a.catalogo === "ifood" ? "Cardápio e operação falando com o iFood de verdade." : "Atenção: cardápio e operação em modo simulado. Para gravar, ligue CATALOG_PROVIDER=ifood na Vercel.";
    }).catch(() => { $("#hom-client", el).textContent = "não consegui ler"; });
    $("#btn-lojas-ifood", el).addEventListener("click", async (e) => {
      const caixa = $("#lojas-ifood", el), bt = e.currentTarget;
      bt.disabled = true;
      try {
        const ls = await api("/api/homologacao/lojas-ifood", { semCache: true });
        caixa.innerHTML = ls.length ? `<dl class="dl mt">${ls.map((x) => `<dt>${esc(x.nome || "Sem nome")}</dt><dd class="sec-txt quebra">${esc(x.id)}${x.razao_social ? ` · ${esc(x.razao_social)}` : ""}</dd>`).join("")}</dl>` : '<p class="nota mt">Nenhuma loja autorizou o app ainda (com o Catálogo em modo simulado a lista fica vazia).</p>';
      } catch (err) { toast(err.message, true); }
      e.currentTarget.disabled = false;
    });
    ligarPeriodo(el, ir);
    const corpo = $("#hom-corpo", el);
    if (!q.get("loja")) { corpo.innerHTML = ""; return; }
    corpo.innerHTML = esqueleto();
    try {
      const r = await api(`/api/homologacao/bi?merchant_id=${encodeURIComponent(mid)}&inicio=${inicio}&fim=${fim}`, { semCache: true });
      const c = r.conferencia, cfg = r.config;
      const linha = (rot, v, bruto) => `<tr><td>${rot}</td><td class="num"><b>${esc(v)}</b></td><td><button class="link" data-copiar="${esc(bruto ?? v)}">Copiar</button></td></tr>`;
      const n2 = (v) => Number(v || 0).toFixed(2);
      corpo.innerHTML = `${cfg.provider !== "ifood" ? `<div class="alerta atencao"><strong>Ainda em demonstração</strong><span>O Locus Hub não está ligado ao iFood: os números abaixo são fictícios. Configure as chaves do app na Vercel (VENDAS_PROVIDER=ifood) antes de preencher o formulário.</span></div>` : !cfg.modo_homologacao ? `<div class="alerta atencao"><strong>Modo de homologação desligado</strong><span>Ligue IFOOD_BI_HOMOLOGACAO=1 na Vercel para o iFood devolver os dados da loja de teste.</span></div>` : `<div class="alerta ok"><strong>Ligado ao iFood em modo de homologação</strong><span>As consultas vão com o aviso de teste que o iFood pede.</span></div>`}
        <div class="grade g2 mt"><div class="cartao"><h2>Paginação</h2><table class="tabela"><tbody>
          ${linha("totalItems", c.paginacao.totalItems)}${linha("totalPages", c.paginacao.totalPages)}${linha("Registros na primeira página", c.paginacao.registros_primeira_pagina)}</tbody></table>
          <p class="nota">Consulta com ${c.paginacao.size} registros por página.</p></div>
        <div class="cartao"><h2>Métricas</h2><p class="nota">Só da primeira página da resposta, que é o que o assistente do iFood confere.</p><table class="tabela"><tbody>
          ${linha("Pedidos concluídos", c.concluidos.pedidos)}${linha("GMV dos concluídos", brl(c.concluidos.gmv), n2(c.concluidos.gmv))}${linha("GMV sem entrega dos concluídos", brl(c.concluidos.gmv_sem_entrega), n2(c.concluidos.gmv_sem_entrega))}
          ${linha("Pedidos cancelados", c.cancelados.pedidos)}${linha("GMV dos cancelados", brl(c.cancelados.gmv), n2(c.cancelados.gmv))}
          ${linha("GMV total (consolidado)", brl(c.consolidado.gmv), n2(c.consolidado.gmv))}${linha("Total de pedidos (consolidado)", c.consolidado.pedidos)}</tbody></table></div></div>
        <details class="cartao mt"><summary><b>Ver a consulta e a resposta do iFood</b></summary><p class="nota">Requisição</p><pre class="codigo">${esc(JSON.stringify(c.requisicao, null, 2))}</pre><p class="nota">Primeira página da resposta</p><pre class="codigo">${esc(JSON.stringify(c.primeira_pagina, null, 2))}</pre></details>
        <h2 class="mt2">Como o painel mostra estes dados</h2><div class="mt">${painelVendas(r.painel)}</div>`;
      $$("[data-copiar]", corpo).forEach((b) => b.addEventListener("click", async () => { try { await navigator.clipboard.writeText(b.dataset.copiar); toast("Copiado."); } catch { toast("Não deu para copiar. Selecione o número e copie à mão.", true); } }));
    } catch (e) {
      corpo.innerHTML = `<div class="cartao">${vazio("Não foi possível consultar o iFood", e.message)}</div>`;
    }
  },
});

const NOMES = () => ({ inicio: "Início", panorama: "Visão da empresa", dashboard: nomeCarteira(), fila: "Fila de trabalho", mapa: "Mapa", avisos: "Avisos", cardapio: "Cardápio", onboarding: "Conexão com o iFood", usuarios: "Equipe", loja: "Loja", pedidos: "Pedidos do WhatsApp", campanhas: "Campanhas isca", vendas: "Vendas no iFood", homologacao: "Homologação iFood", noticias: "Notícias" });
const ICONE_ROTA = { inicio: "inicio", pedidos: "whats", campanhas: "isca", vendas: "vendas", homologacao: "homologacao" };

function menu() {
  const N = NOMES();
  const grupos = [
    ["Dia a dia", [["inicio"], ["fila", estado.aFazer, "critico", "lojas a fazer"], ["pedidos", estado.pedidos, "atencao", "pedidos esperando aprovação"], ["campanhas"], ["avisos", estado.naoLidos, "", "avisos não lidos"], ["noticias"]]],
    ["Lojas", [["dashboard"], ["vendas"], ["mapa"], ["cardapio"], ["onboarding"]]],
    ehAdmin() && ["Empresa", [["panorama"], ["usuarios"], ["homologacao"]]],
  ].filter(Boolean);
  const hash = location.hash.slice(2).split(/[/?]/)[0];
  const atual = hash === "loja" ? "dashboard" : hash;
  $("#nav").innerHTML = grupos.map(([rot, itens]) => `<div class="grupo-nav"><div class="rot">${rot}</div>${itens.map(([k, n, cls, oque]) =>
    `<a href="#/${k}" class="${k === atual ? "ativo" : ""}" ${k === atual ? 'aria-current="page"' : ""}>${ico(ICONE_ROTA[k] || k)}${N[k]}${n ? `<span class="contador ${cls || ""}" title="${n} ${oque}">${n}</span>` : ""}</a>`).join("")}</div>`).join("");
  $("#barra-movel").innerHTML = [["inicio", "Início"], ["fila", "Fila", estado.aFazer, "critico"], ["avisos", "Avisos", estado.naoLidos], ["dashboard", "Lojas"]].map(([k, t, n, cls]) =>
    `<a href="#/${k}" class="${k === atual ? "ativo" : ""}">${ico(k)}<span>${t}</span>${n ? `<i class="contador ${cls || ""}">${n > 99 ? "99+" : n}</i>` : ""}</a>`).join("") + `<button type="button" id="mais-movel">${ico("menu")}<span>Mais</span></button>`;
  $("#mais-movel").addEventListener("click", () => abrirMenu(true));
}

function abrirMenu(aberto) {
  $("#lateral").classList.toggle("aberta", aberto);
  $("#veu").classList.toggle("hidden", !aberto);
}

function definirMigalha(partes, voltar) {
  $("#migalha").innerHTML = partes.map((p, i) => (i === partes.length - 1 ? `<strong>${esc(p)}</strong>` : voltar ? `<a href="${voltar}">${esc(p)}</a>` : esc(p))).join(' <span class="barra">/</span> ');
  document.title = `${partes[partes.length - 1]} · Locus Hub`;
}

function barraPeriodo(rota) {
  const usa = ["panorama", "dashboard", "mapa", "loja"].includes(rota);
  $("#periodo").classList.toggle("hidden", !usa);
  $("#periodo").innerHTML = [7, 30, 90].map((d) => `<button class="${d === estado.dias ? "ativo" : ""}" data-dias="${d}" aria-pressed="${d === estado.dias}" title="Números dos últimos ${d} dias, comparados aos ${d} dias anteriores">${d} dias</button>`).join("");
  $$("#periodo [data-dias]").forEach((b) => b.addEventListener("click", () => {
    estado.dias = Number(b.dataset.dias);
    localStorage.setItem("lh_dias", estado.dias);
    render({ manter: true });
  }));
}

async function atualizarContadores() {
  try {
    const [av, fila, ped] = await Promise.all([api("/api/avisos?so_nao_lidos=true&limite=1", { semCache: true }), api("/api/fila"), api("/api/pedidos", { semCache: true }).catch(() => ({ pendentes: 0 }))]);
    estado.naoLidos = av.nao_lidos;
    estado.pedidos = ped.pendentes;
    estado.aFazer = fila.itens.filter((f) => f.nivel !== "ok" && !f.atendimento).length;
    menu();
  } catch { /* contadores são opcionais */ }
}

async function carregarLojas() {
  return (estado.lojas = await api("/api/lojas"));
}

async function render({ manter = false } = {}) {
  const [rota, param] = location.hash.slice(2).split("?")[0].split("/");
  const tela = TELAS[rota] && (!["panorama", "usuarios", "homologacao"].includes(rota) || ehAdmin()) ? rota : null;
  if (!tela) { location.replace("#/inicio"); return; }
  TELAS.mapa._mapa?.remove();
  TELAS.mapa._mapa = null;
  menu();
  barraPeriodo(tela);
  definirMigalha([NOMES()[tela] || tela]);
  abrirMenu(false);
  const el = $("#tela");
  // Cada render ganha a própria caixa: se o usuário trocar de tela no meio do carregamento,
  // a resposta atrasada cai numa caixa que já saiu da página e não sobrescreve nada.
  const caixa = document.createElement("div");
  const rolagem = window.scrollY;
  if (manter && el.firstElementChild) {
    // Atualização no lugar (depois de uma ação): monta fora da página e troca de uma vez, sem piscar nem perder a posição.
    try { await TELAS[tela](caixa, param); } catch (e) { toast(e.message, true); return; }
    if (location.hash.slice(2).split("?")[0].split("/")[0] !== rota) return;
    el.replaceChildren(caixa);
    if (tela === "mapa") TELAS.mapa._mapa?.invalidateSize();
    window.scrollTo(0, rolagem);
    return;
  }
  caixa.innerHTML = esqueleto();
  el.replaceChildren(caixa);
  window.scrollTo(0, 0);
  try {
    await TELAS[tela](caixa, param);
    if (tela === "mapa") TELAS.mapa._mapa?.invalidateSize();
  } catch (e) {
    if (!estado.usuario) return;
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
    res.innerHTML = achadas.length ? achadas.map((l, i) => `<a href="#/loja/${l.id}" class="${i === sel ? "sel" : ""}" role="option"><span>${esc(l.nome)}</span><span class="sec-txt">${esc(l.cidade)}/${esc(l.uf)}</span></a>`).join("") : `<div class="nota" style="padding:10px">Nenhuma loja com "${esc(inp.value.trim())}"${ehAdmin() ? "" : " na sua carteira"}.</div>`;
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
    if (e.key === "Escape") { fecharModal(); abrirMenu(false); }
  });
}

// ---------- sessão ----------
function sair(motivo = "") {
  estado.token = null;
  estado.usuario = null;
  estado.lojas = null;
  cache.clear();
  localStorage.removeItem("lh_token");
  fecharModal();
  $("#app").classList.add("hidden");
  $("#login").classList.remove("hidden");
  $("#login-erro").textContent = motivo;
  document.title = "Entrar · Locus Hub";
  setTimeout(() => $("#login-form input[name=email]")?.focus(), 0);
}

async function entrar() {
  estado.usuario = await api("/api/auth/me", { semCache: true });
  const u = estado.usuario;
  $("#quem-nome").textContent = u.nome;
  $("#quem-papel").textContent = PAPEL[u.papel] || u.papel;
  $("#quem-iniciais").textContent = iniciais(u.nome);
  $("#demo").classList.toggle("hidden", !u.demonstracao);
  $("#login").classList.add("hidden");
  $("#app").classList.remove("hidden");
  if (!location.hash || location.hash === "#/") history.replaceState(null, "", "#/inicio");
  await render();
  carregarLojas().catch(() => {});
  if (!location.hash.startsWith("#/inicio")) atualizarContadores();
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
$("#ver-senha").addEventListener("click", (e) => {
  const i = $("#login-form input[name=senha]"), ver = i.type === "password";
  i.type = ver ? "text" : "password";
  e.currentTarget.setAttribute("aria-label", ver ? "Esconder senha" : "Mostrar senha");
  e.currentTarget.title = ver ? "Esconder senha" : "Mostrar senha";
});
function aplicarTema(tema, redesenhar = false) {
  document.documentElement.dataset.tema = tema;
  localStorage.setItem("lh_tema", tema);
  document.querySelector('meta[name="theme-color"]').content = tema === "escuro" ? "#1b1b1b" : "#f6f5f1";
  const b = $("#tema"), rot = tema === "escuro" ? "Usar o tema claro" : "Usar o tema escuro";
  b.innerHTML = ico(tema === "escuro" ? "sol" : "lua");
  b.title = rot;
  b.setAttribute("aria-label", rot);
  if (redesenhar && estado.usuario) render({ manter: !location.hash.startsWith("#/mapa") });
}
aplicarTema(temaAtual());
$("#tema").addEventListener("click", () => aplicarTema(temaAtual() === "escuro" ? "claro" : "escuro", true));
$("#esqueci").addEventListener("click", () => $("#esqueci-txt").classList.toggle("hidden"));
$("#sair").addEventListener("click", () => sair());
$("#quem").addEventListener("click", conta);
$("#ajuda").addEventListener("click", ajuda);
$("#demo").addEventListener("click", ajuda);
$("#abrir-menu").addEventListener("click", () => abrirMenu(!$("#lateral").classList.contains("aberta")));
$("#veu").addEventListener("click", () => abrirMenu(false));
window.addEventListener("hashchange", () => { $("#busca").value = ""; $("#resultados").classList.add("hidden"); fecharModal(); if (estado.usuario) render(); });
ligarBuscaGlobal();

if (estado.token) entrar().catch((e) => { if (estado.token) sair(e.message.startsWith("Sem conexão") ? e.message : ""); });
else sair();
