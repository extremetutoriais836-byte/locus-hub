# Locus Hub

Painel interno da Locus Company para gerir a operação iFood das lojas clientes.
Não é PDV: não recebe nem confirma pedido. É a camada de gestão acima disso:
quem cuida de qual loja, o que mudou no cardápio e qual loja precisa de atenção agora.

> Reconstruído do zero em 17/12/2026 a partir dos documentos "Estado do Locus Hub"
> (27/08/2026) e "iFood Developer: o que conseguimos fazer" (15/12/2026). O código
> original ficou em um computador sem acesso.

## O que tem

| Área | Rota(s) | Quem acessa |
|---|---|---|
| Login JWT e papéis | `POST /api/auth/login`, `GET /api/auth/me` | todos |
| Início: por onde começar, o que mudou, semana da carteira | `GET /api/inicio` | todos (recortado) |
| Acompanhamento da loja (assumir, anotar, concluir) e histórico | `POST /api/lojas/{id}/anotacoes`, `GET /api/lojas/{id}/historico` | admin+gestor / todos |
| Trocar a própria senha | `POST /api/auth/senha` | todos |
| Panorama da empresa (KPIs, por gestor, ranking) | `GET /api/panorama` | admin |
| Dashboard da carteira | `GET /api/dashboard` | todos (recortado) |
| Fila de trabalho por gravidade | `GET /api/fila` | todos (recortado) |
| Lojas e detalhe | `GET /api/lojas`, `GET /api/lojas/{id}` | todos (recortado) |
| Cardápio | `GET /api/lojas/{id}/cardapio`, `PATCH /api/itens/{id}` | leitura vê; admin/gestor editam |
| Lote de preço e de **status** | `PATCH /api/itens/lote/preco`, `PATCH /api/itens/lote/status` | admin/gestor |
| Histórico de mutações | `GET /api/lojas/{id}/mutacoes` | todos (recortado) |
| Central de avisos | `GET /api/avisos`, `POST /api/avisos/{id}/lido`, `POST /api/avisos/lidos` | todos (recortado) |
| Onboarding | `GET /api/onboarding`, `POST /api/onboarding/{id}/codigo`, `PATCH /api/onboarding/{id}` | todos / admin+gestor / admin |
| Mapa de calor por UF | `GET /api/mapa-calor` | todos (recortado) |
| Sincronização | `POST /api/cron/sync` (segredo), `POST /api/sync`, `POST /api/lojas/{id}/sync`, `GET /api/sync/execucoes` | cron / admin / admin+gestor |
| **Campanhas isca** (gestor pede em linguagem livre; a isca pausa sozinha ao atingir o limite) | `POST /api/campanhas/pedir`, `POST /api/campanhas/entender`, `GET/POST /api/campanhas`, `POST /api/campanhas/{id}/atualizar`, `POST /api/campanhas/{id}/encerrar`, `POST /api/cron/campanhas` | admin+gestor / todos / cron |
| **Pedidos do WhatsApp** (lojista pede no grupo, gestor aprova) | `POST /api/whatsapp/webhook`, `GET /api/pedidos`, `POST /api/pedidos/{id}/aprovar`, `POST /api/pedidos/{id}/recusar`, `POST /api/pedidos/simular` | Z-API / todos / admin+gestor |
| Usuários e carteiras | `GET/POST/PATCH /api/usuarios`, `PATCH /api/lojas/{id}/gestor` | admin |

Documentação interativa em `/api/docs`.

### Como a experiência foi pensada

O painel responde a uma pergunta: **qual loja precisa de mim agora e o que eu faço?**

- **Início** é a primeira tela de todo mundo: as lojas com pendência em ordem de urgência, cada uma com o motivo em português simples e o próximo passo sugerido (`O_QUE_FAZER` em `app/metricas.py`).
- **Fila de trabalho** tem três abas: A fazer, Em andamento e Tudo certo. *Assumir* avisa a equipe de quem está cuidando, *Anotar* registra o combinado e *Concluir* encerra. Se o problema continuar, a loja volta para A fazer.
- **Página da loja** junta motivo, ação, WhatsApp com mensagem pronta, números e o histórico (anotações da equipe e mudanças no iFood).
- **Cardápio** protege contra erro: mudança de preço de 30% ou mais pede confirmação, toda alteração tem Desfazer e o reajuste em lote é por percentual, com prévia.
- Sem jargão na tela (nada de "desvios", "PDV", "merchant"), ajuda no `?` do topo, boas-vindas no primeiro acesso e aviso de **Demonstração** enquanto `METRICS_PROVIDER=mock`.
- No celular as tabelas viram cartões e há uma barra de atalhos embaixo.

### Pedidos do WhatsApp com aprovação do gestor

1. O lojista escreve no grupo da Locus ("pausa o açaí 500ml e a coca lata", "aumenta o x-salada para 29,90", "sobe 10% todos os açaí", "muda o nome do x-tudo para ...").
2. A Z-API entrega a mensagem em `/api/whatsapp/webhook?token=WHATSAPP_WEBHOOK_TOKEN`. O painel entende o pedido com regras simples (`app/whatsapp/interpretar.py`, sem IA) e cria um pedido **pendente**. Conversa normal do grupo é ignorada. **Nada muda no iFood ainda.**
3. O grupo recebe "Recebemos seu pedido (nº 12)" e o gestor da loja recebe no WhatsApp dele o que vai mudar, com "Responda SIM 12 ou NÃO 12".
4. O gestor aprova respondendo no WhatsApp ou pela tela **Pedidos do WhatsApp**, onde também pode corrigir valores ou desmarcar itens. A aplicação usa o mesmo caminho do cardápio (mutação registrada antes do envio, autor = quem aprovou). O grupo recebe "Pronto!" ou o motivo da recusa.

Grupos aparecem sozinhos na primeira mensagem e o admin liga cada um à loja. Mensagens de números da equipe (cadastrados em "Seu WhatsApp") não viram pedido. Com `WHATSAPP_PROVIDER=mock` nada sai de verdade: as mensagens ficam visíveis dentro de cada pedido e há um campo "Testar uma mensagem".

### Campanhas com produto isca

O gestor escreve o que quer, no painel (**Campanhas isca**) ou no WhatsApp: "na Açaí Centro, pausa o açaí 300ml quando vender 50", "campanha isca: Smash Prime, smash clássico 30 e fritas 20", "quando sair 40 açaí 500ml nas lojas A e B, pausa", "como está a campanha?", "encerra a campanha 3 e volta os itens". O entendimento é por regras (`app/campanhas/entender.py`, sem IA); quando falta algo (loja, produto ou quantidade) o agente pergunta em vez de adivinhar.

- **Como pausa**: o limite vira **estoque** do produto no iFood (Catálogo v2, `POST /inventory` com `productId` e `amount`). O iFood desconta a cada venda e pausa o item sozinho ao zerar, mesmo com o painel fora do ar. Não depende de ler pedidos.
- **Acompanhamento** (`app/campanhas/servico.py`): a cada sincronização (e no botão "Atualizar agora") o painel lê o estoque. Ao ver zero, pausa o item também pelo status, tira o controle de estoque (para o lojista poder reativar depois sem travar), gera o aviso "Produto isca esgotado" e manda WhatsApp para quem criou a campanha e para o gestor da loja.
- **Pelo WhatsApp**: o gestor manda a frase para o número da Locus ou escreve no grupo da loja (aí não precisa dizer a loja) e é executado na hora. Se o **lojista** pedir um limite no grupo, vira pedido que o gestor aprova, como os outros.
- **Conferir na homologação**: os caminhos de estoque (`/inventory`, `/inventory/{productId}`, `/inventory/batchDelete`) e o campo `amount` vêm do OpenAPI público do Catálogo v2; ainda não foram exercitados contra loja real. Na demonstração há "+1 venda (teste)" para ver a pausa acontecer.

### Homologação no iFood (BI e Catálogo)

Regras lidas na documentação do iFood Developer em 17/12/2026.

**Vendas no iFood (BI, módulo Analytics)** · tela *Vendas no iFood* (`GET /api/lojas/{id}/vendas`)
- `POST /analytics/v1.0/merchants/{id}/orders/kpis`, dados até ontem (D-1), sempre agregados.
- Mostra faturamento (GMV) e sem entrega, pedidos, ticket médio, cancelados e taxa, e distribuições por situação, canal, pagamento, quem entrega, dia e hora; seletor de período.
- Token renovado 10 min antes de vencer; retry com backoff só em 429/5xx; erros 400/401/403/404/429 viram mensagem em português; corpo validado antes de sair (agregação obrigatória, período, enum do groupBy, sem duplicados).
- Homologação: é um assistente no portal (Homologação › Nova homologação), sem vídeo. A tela admin *Homologação iFood* (`GET /api/homologacao/bi`) roda a consulta do exemplo oficial na loja de teste e mostra os números que o assistente pede (totalItems, totalPages, registros da 1ª página, pedidos e GMV de concluídos e cancelados, consolidado), com botão de copiar.
- Variáveis: `VENDAS_PROVIDER=ifood`, `IFOOD_BI_CLIENT_ID`, `IFOOD_BI_CLIENT_SECRET` (o app de BI tem chave própria), `IFOOD_BI_HOMOLOGACAO=1` (envia `x-request-homologation: true`), `IFOOD_LOJA_TESTE` (merchant ID padrão).

**Catálogo** · tela *Cardápio*
- *+ Categoria* (`POST /api/lojas/{id}/categorias` → `POST /categories`).
- *+ Novo item* (`POST /api/lojas/{id}/itens` → `PUT /items`): nome ≤ 100, descrição ≤ 500, preço > 0, código do PDV (gerado se vazio), grupos de complementos com mínimo/máximo e opções com preço, preço e situação por canal (`contextModifiers`: Cardápio digital = WHITELABEL, Consumo no local = INDOOR) e horário de venda (`shifts`). IDs em UUID v4. Tudo validado na tela e no servidor antes de sair.
- *Canais e horário* em cada item (`PUT /api/itens/{id}/canais`): só canais usa `PATCH /items/price|status` com `priceByCatalog`/`statusByCatalog`; com horário, reenvia o item completo partindo do `raw` (não perde complementos).
- Lote de preço e de status: um item por chamada (formato da página Endpoints), até 6 em paralelo; 120 itens saem em poucos segundos. `IFOOD_ITEM_WRITE_LEGACY=1` volta ao envio em lista.
- Erros do iFood (CONFLICT, NOT_FOUND, VALIDATION_ERROR, 4xx/5xx) viram mensagem clara na tela; timeout e 5xx têm retry com backoff, 4xx não.
- Estoque: o guia de disponibilidade de dez/2026 usa `quantity` (antes `amount`); a leitura aceita os dois.
- Loja de teste: o admin coloca no painel pela tela *Homologação iFood* (`POST /api/homologacao/loja-teste`), já conectada e sincronizada.
- A conferir no chamado: a documentação mostra três formatos diferentes para preço/status em lote e não detalha `shifts`.

### Regras de produto

- **Isolamento de carteira**: aplicado no servidor em toda consulta (`app/escopo.py`). Admin vê tudo; gestor só as lojas dele; leitura vê a carteira do gestor ao qual está vinculado. Loja de outra carteira responde 404.
- **Semáforo que não mente** (`app/metricas.py`): fechada fora do horário é expediente encerrado, não incidente. Queda só conta quando o faturamento dos últimos 7 dias cai 8% **e** fica 1,3 desvio abaixo da média das 12 semanas anteriores daquela loja. Penalidade, repasse bloqueado e PDV desconectado são críticos; pausa é atenção.
- **Origem da mudança** (`app/sync.py`): o iFood não expõe log de auditoria. Mudanças são detectadas por diff de snapshot; quando batem com uma mutação feita pelo painel viram `LOCUS` com autor, senão `EXTERNO` (sabemos o quê e quando, nunca quem).

### Defeitos do sistema antigo já corrigidos

1. **Edição de item apagava `contextModifiers` e complementos.** O PUT de item do iFood substitui o item inteiro. Agora o payload parte sempre do item completo guardado do iFood e só troca nome/descrição (`app/ifood/payload.py`); se a cópia local estiver incompleta, a edição é recusada (409) em vez de apagar dados. Teste: `tests/test_api.py::test_editar_nome_nao_apaga_complementos_no_ifood`.
2. **Faltava rota de status em lote**: `PATCH /api/itens/lote/status` (até 500 itens, agrupados por loja numa chamada só ao iFood).
3. **`JWT_SECRET` com valor padrão**: com `ENV=prod` a API recusa subir sem `JWT_SECRET` (mínimo 32 caracteres) e sem `CRON_SECRET`. Em dev, gera um segredo aleatório por processo.
4. Cliente iFood: cache de token usa o `expiresIn` real (3h), headers do chamador sobrevivem ao retry, endpoints de escrita atrás de `IFOOD_ITEM_WRITE_LEGACY`.

Toda escrita registra a mutação **antes** do envio; se o iFood recusar, a API devolve 502 com os valores antigos e a tela desfaz a mudança.

## Rodar local

```bash
cd backend
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
python seed.py                 # cria locus_hub.db com dados fictícios (APAGA o banco)
uvicorn app.main:app --reload  # http://localhost:8000
pytest -q                      # 21 testes
```

Acessos do seed (senha `locus2026`): `isaac@locus.local` (admin), `daniel@locus.local` (gestor), `karolaine@locus.local` (leitura, carteira do Daniel). Os outros gestores seguem o padrão `nome@locus.local`.

O seed gera 160 lojas fictícias (AL 132, SC 28), 7 gestores, 58.400 métricas diárias (12 meses), cardápio com complementos e preços por canal nas lojas conectadas, 214 avisos e 8 mudanças "feitas no Portal" pendentes, que aparecem como EXTERNO na primeira sincronização.

Variáveis em `backend/.env.example`. Com `CATALOG_PROVIDER=mock` tudo funciona sem iFood; `CATALOG_PROVIDER=ifood` usa a API oficial e só funciona depois da homologação.

## Deploy

1. **Supabase**: as tabelas ficam no schema `locus` (fora do `public`, que a API REST do Supabase expõe), acessado por um papel próprio `locus_app`. `DATABASE_URL` usa o pooler em modo Transaction (porta **6543**), usuário `locus_app.<ref-do-projeto>`.
2. **Vercel**: a API roda em `api/index.py` na região `gru1` (São Paulo, ao lado do banco em sa-east-1) e as telas saem direto da pasta `frontend` como arquivos estáticos (`vercel.json`). Variáveis: `ENV=prod`, `DATABASE_URL`, `DB_SCHEMA=locus`, `JWT_SECRET`, `CRON_SECRET`, `SEED_SENHA`, `METRICS_PROVIDER=mock`, `CATALOG_PROVIDER=mock` (até homologar), `IFOOD_CLIENT_ID`, `IFOOD_CLIENT_SECRET`.
3. **Carga inicial**: com `SETUP_ENABLED=1`, `GET /api/setup` cria as tabelas e popula o banco, só se ele estiver vazio. Depois remova `SETUP_ENABLED`.
3. **Agendador de 30 min**: o cron do Vercel grátis roda 1x/dia (já em `vercel.json`). O workflow `.github/workflows/sync-30min.yml` chama `/api/cron/sync` a cada 30 min assim que os segredos `LOCUS_HUB_URL` e `CRON_SECRET` existirem no GitHub.

## Pendências conhecidas

- Homologação iFood (Merchant + Catalog) não aberta; nenhuma loja real conectada.
- Métricas são semeadas (`METRICS_PROVIDER=mock`). Próximo passo: provider de BI/Analytics (`POST /merchants/{id}/orders/kpis`).
- Interface só em pt-BR; confirmar com o iFood se o critério de idioma se aplica.
- Endereços de escrita de preço/status do item precisam ser confirmados com o iFood (pergunta 6 do doc de 15/12).
