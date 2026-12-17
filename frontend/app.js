"use strict";
// Locus Hub: SPA sem build step. Rotas por hash.

const API = window.PADRAO_API_BASE || "";
const estado = { token: localStorage.getItem("lh_token"), usuario: null, naoLidos: 0 };

// ---------- utilidades ----------
const $ = (s, el = document) => el.querySelector(s);
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const brl = (v) => (v ?? 0).toLocaleString("pt-BR", { style: "currency", currency: "BRL" });
const int = (v) => (v ?? 0).toLocaleString("pt-BR");
const pct = (v, casas = 1) => (v == null ? "–" : (v * 100).toLocaleString("pt-BR", { maximumFractionDigits: casas }) + "%");
const dataHora = (iso) => (iso ? new Date(iso + (iso.endsWith("Z") ? "" : "Z")).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" }) : "–");
const NIVEL = { critico: "Crítico", atencao: "Atenção", ok: "OK" };

function variacao(v, inverter = false) {
  if (v == null) return '<span class="var">–</span>';
  const bom = inverter ? v < 0 : v > 0;
  return `<span class="var ${v === 0 ? "" : bom ? "pos" : "neg"}">${v > 0 ? "▲" : v < 0 ? "▼" : ""} ${pct(Math.abs(v))} vs período anterior</span>`;
}

function toast(msg, erro = false) {
  const t = $("#toast");
  t.textContent = msg;
  t.className = "toast" + (erro ? " erro" : "");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => t.classList.add("hidden"), 4000);
}

async function api(caminho, opcoes = {}) {
  const r = await fetch(API + caminho, {
    ...opcoes,
    headers: { "Content-Type": "application/json", ...(estado.token ? { Authorization: `Bearer ${estado.token}` } : {}), ...(opcoes.headers || {}) },
    body: opcoes.body ? JSON.stringify(opcoes.body) : undefined,
  });
  if (r.status === 401 && caminho !== "/api/auth/login") {
    sair();
    throw new Error("Sessão expirada");
  }
  const dados = r.status === 204 ? null : await r.json().catch(() => null);
  if (!r.ok) {
    const det = dados?.detail;
    const e = new Error(typeof det === "string" ? det : det?.erro || (Array.isArray(det) ? det.map((d) => d.msg).join("; ") : `Erro ${r.status}`));
    e.detalhe = det;
    throw e;
  }
  return dados;
}

const podeEditar = () => ["admin", "gestor"].includes(estado.usuario?.papel);
const ehAdmin = () => estado.usuario?.papel === "admin";

// ---------- gráfico simples ----------
function grafico(serie, campo = "faturamento") {
  if (!serie?.length) return '<p class="nota">Sem dados.</p>';
  const W = 800, H = 180, P = 24;
  const vals = serie.map((p) => p[campo]);
  const max = Math.max(...vals) || 1;
  const x = (i) => P + (i * (W - 2 * P)) / Math.max(1, serie.length - 1);
  const y = (v) => H - P - (v / max) * (H - 2 * P);
  const pts = vals.map((v, i) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(" ");
  const area = `${P},${H - P} ${pts} ${x(vals.length - 1)},${H - P}`;
  return `<svg class="grafico" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" role="img" aria-label="Faturamento diário">
    <polygon points="${area}" fill="#3b5bdb" opacity=".08"/>
    <polyline points="${pts}" fill="none" stroke="#3b5bdb" stroke-width="2"/>
    <text x="${P}" y="14" font-size="11" fill="#5b6072">${esc(brl(max))}</text>
    <text x="${P}" y="${H - 6}" font-size="11" fill="#5b6072">${esc(serie[0].data)}</text>
    <text x="${W - P}" y="${H - 6}" font-size="11" fill="#5b6072" text-anchor="end">${esc(serie[serie.length - 1].data)}</text>
  </svg>`;
}

function kpis(resumo) {
  const a = resumo.atual, v = resumo.variacao;
  return `<div class="grade g4">
    <div class="cartao kpi"><div class="rotulo">Faturamento</div><div class="valor">${brl(a.faturamento)}</div>${variacao(v.faturamento)}</div>
    <div class="cartao kpi"><div class="rotulo">Pedidos</div><div class="valor">${int(a.pedidos)}</div>${variacao(v.pedidos)}</div>
    <div class="cartao kpi"><div class="rotulo">Ticket médio</div><div class="valor">${brl(a.ticket)}</div>${variacao(v.ticket)}</div>
    <div class="cartao kpi"><div class="rotulo">Cancelamento</div><div class="valor">${pct(a.cancelamento)}</div>${variacao(v.cancelamento, true)}</div>
    <div class="cartao kpi"><div class="rotulo">Avaliação média</div><div class="valor">${a.nota ? a.nota.toLocaleString("pt-BR") : "–"}</div><span class="var">${int(a.avaliacoes)} avaliações</span></div>
  </div>`;
}

const semaforo = (s) => `<div class="semaforo">
  <span class="pill critico">${s.critico} crítico</span><span class="pill atencao">${s.atencao} atenção</span><span class="pill ok">${s.ok} ok</span></div>`;

function tabelaRanking(linhas, limite = 15) {
  return `<table><thead><tr><th>Loja</th><th>UF</th><th>Gestor</th><th class="num">Faturamento</th><th class="num">Pedidos</th><th class="num">Ticket</th><th class="num">Variação</th></tr></thead><tbody>
    ${linhas.slice(0, limite).map((l) => `<tr class="clicavel" data-loja="${l.loja_id}"><td>${esc(l.nome)}</td><td>${esc(l.uf)}</td><td>${esc(l.gestor || "–")}</td>
      <td class="num">${brl(l.faturamento)}</td><td class="num">${int(l.pedidos)}</td><td class="num">${brl(l.ticket)}</td><td class="num">${variacao(l.variacao).replace(" vs período anterior", "")}</td></tr>`).join("")}
  </tbody></table>`;
}

function ligarLinhasLoja(raiz) {
  raiz.querySelectorAll("[data-loja]").forEach((tr) => tr.addEventListener("click", () => (location.hash = `#/cardapio/${tr.dataset.loja}`)));
}

// ---------- telas ----------
const TELAS = {
  async panorama(el) {
    const d = await api("/api/panorama");
    el.innerHTML = `<div class="cabeca"><div><h1>Panorama</h1><p class="sub">Empresa inteira · ${d.total_lojas} lojas · ${d.resumo.periodo.de} a ${d.resumo.periodo.ate}</p></div>${semaforo(d.semaforo)}</div>
      ${kpis(d.resumo)}
      <div class="cartao" style="margin-top:14px"><h2>Faturamento diário (90 dias)</h2>${grafico(d.serie)}</div>
      <div class="cartao" style="margin-top:14px"><h2>Por gestor</h2><table><thead><tr><th>Gestor</th><th class="num">Lojas</th><th class="num">Faturamento</th><th class="num">Variação</th><th class="num">Ticket</th><th class="num">Cancel.</th><th>Semáforo</th></tr></thead><tbody>
        ${d.por_gestor.map((g) => `<tr><td>${esc(g.gestor)}</td><td class="num">${g.lojas}</td><td class="num">${brl(g.atual.faturamento)}</td><td class="num">${variacao(g.variacao.faturamento).replace(" vs período anterior", "")}</td><td class="num">${brl(g.atual.ticket)}</td><td class="num">${pct(g.atual.cancelamento)}</td><td>${semaforo(g.semaforo)}</td></tr>`).join("")}
      </tbody></table></div>
      <div class="grade g2" style="margin-top:14px">
        <div class="cartao"><h2>Maiores faturamentos</h2>${tabelaRanking(d.ranking, 10)}</div>
        <div class="cartao"><h2>Maiores quedas</h2>${tabelaRanking([...d.ranking].filter((r) => r.variacao != null).sort((a, b) => a.variacao - b.variacao), 10)}</div>
      </div>`;
    ligarLinhasLoja(el);
  },

  async dashboard(el) {
    const d = await api("/api/dashboard");
    const titulo = ehAdmin() ? "Dashboard" : estado.usuario.papel === "leitura" ? "Dashboard da carteira" : "Minha carteira";
    el.innerHTML = `<div class="cabeca"><div><h1>${titulo}</h1><p class="sub">${d.total_lojas} lojas · ${d.resumo.periodo.de} a ${d.resumo.periodo.ate}</p></div>${semaforo(d.semaforo)}</div>
      ${kpis(d.resumo)}
      <div class="cartao" style="margin-top:14px"><h2>Faturamento diário (90 dias)</h2>${grafico(d.serie)}</div>
      <div class="cartao" style="margin-top:14px"><h2>Lojas</h2>${tabelaRanking(d.ranking, 200)}</div>`;
    ligarLinhasLoja(el);
  },

  async fila(el) {
    const nivel = new URLSearchParams(location.hash.split("?")[1] || "").get("nivel") || "";
    const d = await api("/api/fila" + (nivel ? `?nivel=${nivel}` : ""));
    el.innerHTML = `<div class="cabeca"><div><h1>Fila de trabalho</h1><p class="sub">Lojas ordenadas por gravidade, com o motivo por extenso. Fechada fora do horário não é incidente.</p></div>
      <div class="filtros">${["", "critico", "atencao", "ok"].map((n) => `<button class="${n === nivel ? "" : "sec"}" data-nivel="${n}">${n ? NIVEL[n] + ` (${d.contagem[n]})` : "Todas"}</button>`).join("")}</div></div>
      <div class="cartao"><table><thead><tr><th>Nível</th><th>Loja</th><th>Gestor</th><th>Operação</th><th>Motivo</th><th class="num">Fat. 7 dias</th></tr></thead><tbody>
      ${d.itens.map((f) => `<tr class="clicavel" data-loja="${f.loja_id}"><td><span class="pill ${f.nivel}">${NIVEL[f.nivel]}</span></td>
        <td>${esc(f.nome)}<div class="nota">${esc(f.cidade)}/${esc(f.uf)}</div></td><td>${esc(f.gestor || "–")}</td>
        <td><span class="pill neutro">${esc(f.status_texto)}</span></td>
        <td><ul class="motivos">${f.motivos.map((m) => `<li>${esc(m)}</li>`).join("")}</ul></td><td class="num">${brl(f.fat_7d)}</td></tr>`).join("")}
      </tbody></table></div>`;
    el.querySelectorAll("[data-nivel]").forEach((b) => b.addEventListener("click", () => (location.hash = "#/fila" + (b.dataset.nivel ? `?nivel=${b.dataset.nivel}` : ""))));
    ligarLinhasLoja(el);
  },

  async cardapio(el, lojaId) {
    const lojas = await api("/api/lojas");
    const conectadas = lojas.filter((l) => l.status_conexao === "conectada");
    lojaId = lojaId || conectadas[0]?.id;
    const opcoes = lojas.map((l) => `<option value="${l.id}" ${String(l.id) === String(lojaId) ? "selected" : ""}>${esc(l.nome)} (${esc(l.uf)})${l.status_conexao !== "conectada" ? " · não conectada" : ""}</option>`).join("");
    if (!lojaId) {
      el.innerHTML = `<h1>Cardápio</h1><p class="sub">Nenhuma loja na sua carteira.</p>`;
      return;
    }
    const [loja, cat] = await Promise.all([api(`/api/lojas/${lojaId}`), api(`/api/lojas/${lojaId}/cardapio`)]);
    const editavel = podeEditar() && loja.status_conexao === "conectada";
    el.innerHTML = `<div class="cabeca"><div><h1>Cardápio</h1><p class="sub">${cat.total_itens} itens · ${cat.pausados} pausados · semáforo <span class="pill ${loja.semaforo.nivel}">${NIVEL[loja.semaforo.nivel]}</span></p></div>
        <div class="filtros"><select id="sel-loja">${opcoes}</select>${editavel ? '<button class="sec" id="btn-sync">Sincronizar agora</button>' : ""}</div></div>
      ${loja.semaforo.motivos.length ? `<div class="cartao" style="margin-bottom:14px"><ul class="motivos">${loja.semaforo.motivos.map((m) => `<li>${esc(m)}</li>`).join("")}</ul></div>` : ""}
      ${loja.status_conexao !== "conectada" ? '<div class="cartao">Loja ainda não autorizou o acesso no iFood. Gere o código de vínculo em Onboarding.</div>' : ""}
      <div class="cartao" id="lista">${cat.categorias.map((c) => `<div class="cat"><h2>${esc(c.nome)}</h2>${c.itens.map((i) => linhaItem(i, editavel)).join("")}</div>`).join("")}</div>
      ${editavel ? `<div class="barra-lote hidden" id="lote"><strong id="lote-n"></strong>
        <button data-lote="UNAVAILABLE">Pausar selecionados</button><button class="sec" data-lote="AVAILABLE">Reativar selecionados</button>
        <span style="margin-left:auto" class="nota">Novo preço:</span><input id="lote-preco" type="number" step="0.01" min="0.01" style="width:110px"><button class="sec" id="lote-aplicar-preco">Aplicar</button></div>` : ""}
      <p class="nota">Edições são registradas antes do envio ao iFood. Se o iFood recusar, a tela volta ao valor anterior. Editar nome ou descrição preserva complementos e preços por canal.</p>`;
    $("#sel-loja").addEventListener("change", (e) => (location.hash = `#/cardapio/${e.target.value}`));
    if (!editavel) return;
    $("#btn-sync").addEventListener("click", async () => {
      try { const r = await api(`/api/lojas/${lojaId}/sync`, { method: "POST" }); toast(`Sincronizado: ${r.avisos_gerados} avisos novos`); atualizarBadge(); render(); }
      catch (e) { toast(e.message, true); }
    });
    ligarItens(el, lojaId);
  },

  async avisos(el) {
    const q = new URLSearchParams(location.hash.split("?")[1] || "");
    const filtro = q.get("f") || "";
    const params = filtro === "nao_lidos" ? "?so_nao_lidos=true" : filtro ? `?origem=${filtro}` : "";
    const d = await api("/api/avisos" + params);
    el.innerHTML = `<div class="cabeca"><div><h1>Central de avisos</h1><p class="sub">Mudanças de cardápio e operação detectadas por comparação de snapshots. O iFood não informa quem alterou no Portal do Parceiro: essas aparecem como EXTERNO.</p></div>
      <div class="filtros">${[["", "Todos"], ["nao_lidos", `Não lidos (${d.nao_lidos})`], ["LOCUS", "Feitos pelo painel"], ["EXTERNO", "Externos"]].map(([v, t]) => `<button class="${v === filtro ? "" : "sec"}" data-f="${v}">${t}</button>`).join("")}
      <button class="link" id="ler-todos">Marcar todos como lidos</button></div></div>
      <div class="cartao">${d.itens.length ? d.itens.map((a) => `<div class="aviso ${a.lido ? "" : "nao-lido"}" data-id="${a.id}">
        <div><div class="titulo">${esc(a.titulo)}</div><div>${esc(a.detalhe)}</div>
        <div class="meta"><a href="#/cardapio/${a.loja_id}">${esc(a.loja)}</a> · ${dataHora(a.criado_em)} · ${a.origem === "LOCUS" ? `<span class="pill locus">Locus · ${esc(a.autor || "")}</span>` : '<span class="pill neutro">EXTERNO · autor desconhecido</span>'}</div></div>
        <div>${a.lido ? '<span class="nota">lido</span>' : '<button class="sec" data-lido>Marcar lido</button>'}</div></div>`).join("") : '<p class="nota">Nada por aqui.</p>'}</div>`;
    el.querySelectorAll("[data-f]").forEach((b) => b.addEventListener("click", () => (location.hash = "#/avisos" + (b.dataset.f ? `?f=${b.dataset.f}` : ""))));
    el.querySelectorAll("[data-lido]").forEach((b) => b.addEventListener("click", async () => {
      const id = b.closest("[data-id]").dataset.id;
      await api(`/api/avisos/${id}/lido`, { method: "POST" });
      b.closest(".aviso").classList.remove("nao-lido");
      b.replaceWith(Object.assign(document.createElement("span"), { className: "nota", textContent: "lido" }));
      atualizarBadge();
    }));
    $("#ler-todos").addEventListener("click", async () => { await api("/api/avisos/lidos", { method: "POST", body: {} }); atualizarBadge(); render(); });
  },

  async onboarding(el) {
    const d = await api("/api/onboarding");
    const rot = { pendente: "Pendente", convidada: "Convidada", conectada: "Conectada" };
    const cls = { pendente: "critico", convidada: "atencao", conectada: "ok" };
    el.innerHTML = `<div class="cabeca"><div><h1>Onboarding</h1><p class="sub">Cada lojista precisa autorizar a Locus no Portal do Parceiro. A liberação leva até 10 minutos por loja.</p></div>
      <div class="semaforo">${Object.keys(rot).map((k) => `<span class="pill ${cls[k]}">${d.contagem[k]} ${rot[k].toLowerCase()}</span>`).join("")}</div></div>
      <div class="cartao"><table><thead><tr><th>Loja</th><th>Gestor</th><th>Responsável</th><th>Status</th><th>Código</th><th></th></tr></thead><tbody>
      ${d.lojas.map((l) => `<tr><td>${esc(l.nome)}<div class="nota">${esc(l.uf)}</div></td><td>${esc(l.gestor || "–")}</td><td>${esc(l.responsavel)}<div class="nota">${esc(l.whatsapp)}</div></td>
        <td><span class="pill ${cls[l.status_conexao]}">${rot[l.status_conexao]}</span></td><td>${esc(l.codigo_vinculo || "–")}<div class="nota">${l.codigo_gerado_em ? dataHora(l.codigo_gerado_em) : ""}</div></td>
        <td>${podeEditar() && l.status_conexao !== "conectada" ? `<button class="sec" data-codigo="${l.id}">${l.codigo_vinculo ? "Gerar novo código" : "Gerar código"}</button>` : ""}</td></tr>`).join("")}
      </tbody></table></div>`;
    el.querySelectorAll("[data-codigo]").forEach((b) => b.addEventListener("click", async () => {
      try {
        const r = await api(`/api/onboarding/${b.dataset.codigo}/codigo`, { method: "POST" });
        modal(`<h2>Código ${esc(r.codigo)}</h2><p class="nota">Mensagem pronta para o WhatsApp do responsável:</p><textarea id="msg">${esc(r.mensagem)}</textarea>
          <div class="acoes"><button class="sec" data-fechar>Fechar</button><button class="sec" id="copiar">Copiar</button>${r.whatsapp ? `<a href="https://wa.me/${esc(r.whatsapp)}?text=${encodeURIComponent(r.mensagem)}" target="_blank" rel="noopener"><button>Abrir WhatsApp</button></a>` : ""}</div>`,
          () => render());
        $("#copiar").addEventListener("click", () => { navigator.clipboard.writeText($("#msg").value); toast("Mensagem copiada"); });
      } catch (e) { toast(e.message, true); }
    }));
  },

  async mapa(el) {
    const d = await api("/api/mapa-calor");
    const porUf = Object.fromEntries(d.estados.map((e) => [e.uf, e]));
    // Mapa em grade (tile map) do Brasil: cada UF em uma célula aproximando sua posição.
    const GRADE = [
      ["", "RR", "AP", "", "", "", ""], ["", "AM", "PA", "MA", "CE", "RN", ""], ["AC", "RO", "TO", "PI", "PB", "PE", ""],
      ["", "MT", "GO", "BA", "SE", "AL", ""], ["", "MS", "DF", "MG", "ES", "", ""], ["", "PR", "SP", "RJ", "", "", ""], ["", "SC", "", "", "", "", ""], ["", "RS", "", "", "", "", ""],
    ];
    const cor = (i) => `rgba(59,91,219,${0.25 + 0.75 * i})`;
    el.innerHTML = `<div class="cabeca"><div><h1>Mapa de calor</h1><p class="sub">Faturamento dos últimos ${d.dias} dias por estado, na sua carteira (${d.total_lojas} lojas). A intensidade é relativa ao maior estado que você enxerga.</p></div></div>
      <div class="grade g2"><div class="cartao"><div class="mapa">${GRADE.flat().map((uf) => {
        if (!uf) return "<div></div>";
        const e = porUf[uf];
        return e ? `<div class="uf tem" style="background:${cor(e.intensidade)}" title="${uf}: ${e.lojas} lojas · ${brl(e.faturamento)}">${uf}</div>` : `<div class="uf">${uf}</div>`;
      }).join("")}</div></div>
      <div class="cartao"><table><thead><tr><th>UF</th><th class="num">Lojas</th><th class="num">Faturamento</th><th class="num">Pedidos</th><th>Semáforo</th></tr></thead><tbody>
        ${d.estados.sort((a, b) => b.faturamento - a.faturamento).map((e) => `<tr><td>${e.uf}</td><td class="num">${e.lojas}</td><td class="num">${brl(e.faturamento)}</td><td class="num">${int(e.pedidos)}</td><td>${semaforo(e)}</td></tr>`).join("")}
      </tbody></table></div></div>`;
  },

  async usuarios(el) {
    const us = await api("/api/usuarios");
    const gestores = us.filter((u) => u.papel === "gestor");
    el.innerHTML = `<div class="cabeca"><div><h1>Usuários</h1><p class="sub">Admin vê a empresa toda. Gestor vê só a própria carteira. Leitura vê a carteira do gestor vinculado, sem editar.</p></div><button id="novo">Novo usuário</button></div>
      <div class="cartao"><table><thead><tr><th>Nome</th><th>E-mail</th><th>Papel</th><th>Carteira</th><th class="num">Lojas</th><th>Ativo</th></tr></thead><tbody>
      ${us.map((u) => `<tr><td>${esc(u.nome)}</td><td>${esc(u.email)}</td><td>${esc(u.papel)}</td><td>${esc(u.carteira_de_id ? us.find((g) => g.id === u.carteira_de_id)?.nome : "–")}</td><td class="num">${u.papel === "gestor" ? u.lojas : ""}</td>
        <td>${u.id === estado.usuario.id ? "sim" : `<input type="checkbox" data-ativo="${u.id}" ${u.ativo ? "checked" : ""} style="width:auto">`}</td></tr>`).join("")}
      </tbody></table></div>`;
    el.querySelectorAll("[data-ativo]").forEach((c) => c.addEventListener("change", async () => {
      try { await api(`/api/usuarios/${c.dataset.ativo}`, { method: "PATCH", body: { ativo: c.checked } }); toast("Atualizado"); }
      catch (e) { c.checked = !c.checked; toast(e.message, true); }
    }));
    $("#novo").addEventListener("click", () => {
      modal(`<h2>Novo usuário</h2><form id="f-user" class="grade">
        <input name="nome" placeholder="Nome" required><input name="email" type="email" placeholder="E-mail" required>
        <input name="senha" type="password" placeholder="Senha (mín. 8)" minlength="8" required>
        <select name="papel"><option value="gestor">Gestor</option><option value="leitura">Leitura</option><option value="admin">Admin</option></select>
        <select name="carteira_de_id"><option value="">Carteira (só para leitura)</option>${gestores.map((g) => `<option value="${g.id}">${esc(g.nome)}</option>`).join("")}</select>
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
  return `<div class="item ${i.status === "AVAILABLE" ? "" : "pausado"}" data-item="${i.id}">
    <div>${editavel ? `<input type="checkbox" data-sel style="width:auto">` : ""}</div>
    <div><div class="nome" ${editavel ? 'data-editar title="Clique para editar nome e descrição" style="cursor:pointer"' : ""}>${esc(i.nome)}</div><div class="meta">${esc(i.descricao)}</div><div class="meta">${esc(meta)}</div></div>
    <div>${editavel ? `<input class="preco" type="number" step="0.01" min="0.01" value="${i.preco.toFixed(2)}" data-preco>` : `<div class="num">${brl(i.preco)}</div>`}</div>
    <div>${editavel ? `<button class="sec" data-status>${i.status === "AVAILABLE" ? "Pausar" : "Reativar"}</button>` : `<span class="pill ${i.status === "AVAILABLE" ? "ok" : "neutro"}">${i.status === "AVAILABLE" ? "à venda" : "pausado"}</span>`}</div>
    <div class="nota">${i.status === "AVAILABLE" ? "à venda" : "pausado"}</div></div>`;
}

function ligarItens(el, lojaId) {
  const patch = async (linha, corpo, desfazer) => {
    try { await api(`/api/itens/${linha.dataset.item}`, { method: "PATCH", body: corpo }); toast("Salvo no iFood"); return true; }
    catch (e) { desfazer(); toast(e.message, true); return false; }
  };
  el.querySelectorAll("[data-item]").forEach((linha) => {
    const preco = linha.querySelector("[data-preco]");
    preco?.addEventListener("change", async () => {
      const anterior = preco.defaultValue;
      const v = Number(preco.value);
      if (!(v > 0)) { preco.value = anterior; return; }
      if (await patch(linha, { preco: v }, () => (preco.value = anterior))) preco.defaultValue = preco.value;
    });
    linha.querySelector("[data-status]")?.addEventListener("click", async (ev) => {
      const b = ev.target;
      const pausar = b.textContent === "Pausar";
      // otimista: muda já; volta se o iFood recusar
      const aplicar = (p) => { linha.classList.toggle("pausado", p); b.textContent = p ? "Reativar" : "Pausar"; linha.lastElementChild.textContent = p ? "pausado" : "à venda"; };
      aplicar(pausar);
      await patch(linha, { status: pausar ? "UNAVAILABLE" : "AVAILABLE" }, () => aplicar(!pausar));
    });
    linha.querySelector("[data-editar]")?.addEventListener("click", () => {
      const nome = linha.querySelector(".nome").textContent;
      const desc = linha.querySelector(".meta").textContent;
      modal(`<h2>Editar item</h2><label>Nome<input id="ed-nome" maxlength="200" value="${esc(nome)}"></label><label>Descrição<textarea id="ed-desc" maxlength="1000">${esc(desc)}</textarea></label>
        <p class="nota">Complementos e preços por canal são preservados.</p><div class="acoes"><button class="sec" data-fechar>Cancelar</button><button id="ed-salvar">Salvar</button></div>`);
      $("#ed-salvar").addEventListener("click", async () => {
        const n = $("#ed-nome").value.trim(), d = $("#ed-desc").value.trim();
        fecharModal();
        linha.querySelector(".nome").textContent = n;
        linha.querySelector(".meta").textContent = d;
        await patch(linha, { nome: n, descricao: d }, () => { linha.querySelector(".nome").textContent = nome; linha.querySelector(".meta").textContent = desc; });
      });
    });
  });

  const barra = $("#lote");
  const selecionados = () => [...el.querySelectorAll("[data-sel]:checked")].map((c) => Number(c.closest("[data-item]").dataset.item));
  el.querySelectorAll("[data-sel]").forEach((c) => c.addEventListener("change", () => {
    const n = selecionados().length;
    barra.classList.toggle("hidden", !n);
    $("#lote-n").textContent = `${n} selecionado(s)`;
  }));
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
  f.innerHTML = `<div class="modal">${html}</div>`;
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

// ---------- navegação ----------
function menu() {
  const itens = [
    ehAdmin() && ["panorama", "Panorama"],
    ["dashboard", ehAdmin() ? "Dashboard" : "Minha carteira"],
    ["fila", "Fila de trabalho"],
    ["cardapio", "Cardápio"],
    ["avisos", "Avisos"],
    ["onboarding", "Onboarding"],
    ["mapa", "Mapa de calor"],
    ehAdmin() && ["usuarios", "Usuários"],
  ].filter(Boolean);
  const atual = location.hash.slice(2).split(/[/?]/)[0];
  $("#nav").innerHTML = itens.map(([k, t]) => `<a href="#/${k}" class="${k === atual ? "ativo" : ""}">${t}${k === "avisos" && estado.naoLidos ? `<span class="badge">${estado.naoLidos}</span>` : ""}</a>`).join("");
}

async function atualizarBadge() {
  try { estado.naoLidos = (await api("/api/avisos?so_nao_lidos=true&limite=1")).nao_lidos; menu(); } catch {}
}

async function render() {
  const [rota, param] = location.hash.slice(2).split("?")[0].split("/");
  const padrao = ehAdmin() ? "panorama" : "dashboard";
  const tela = TELAS[rota] && (rota !== "panorama" || ehAdmin()) && (rota !== "usuarios" || ehAdmin()) ? rota : null;
  if (!tela) { location.hash = `#/${padrao}`; return; }
  menu();
  const el = $("#tela");
  el.innerHTML = '<p class="nota">Carregando…</p>';
  try { await TELAS[tela](el, param); }
  catch (e) { el.innerHTML = `<p class="erro">${esc(e.message)}</p>`; }
}

function sair() {
  estado.token = null;
  estado.usuario = null;
  localStorage.removeItem("lh_token");
  $("#app").classList.add("hidden");
  $("#login").classList.remove("hidden");
}

async function entrar() {
  estado.usuario = await api("/api/auth/me");
  $("#quem-nome").textContent = estado.usuario.nome;
  $("#quem-papel").textContent = estado.usuario.papel;
  $("#login").classList.add("hidden");
  $("#app").classList.remove("hidden");
  await render();
  atualizarBadge();
}

$("#login-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const f = Object.fromEntries(new FormData(ev.target));
  f.email = (f.email || "").trim();
  f.senha = (f.senha || "").trim();
  try {
    const r = await api("/api/auth/login", { method: "POST", body: f });
    estado.token = r.token;
    localStorage.setItem("lh_token", r.token);
    $("#login-erro").textContent = "";
    await entrar();
  } catch (e) { $("#login-erro").textContent = e.message; }
});
$("#sair").addEventListener("click", sair);
window.addEventListener("hashchange", () => estado.usuario && render());

if (estado.token) entrar().catch(sair);
else sair();
