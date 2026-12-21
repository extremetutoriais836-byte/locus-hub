"""Notícias do Hub: novidades do produto e orientações para a equipe.

Ficam no código (e não no banco) porque são poucas e entram junto com a versão que descrevem.
Cada matéria tem uma capa em frontend/assets/noticias/<slug>.jpg. O corpo é uma lista de blocos:
("p", texto), ("h", subtítulo) ou ("lista", [itens]).
"""
from __future__ import annotations

NOTICIAS: list[dict] = [
    {
        "slug": "novo-visual",
        "titulo": "O Hub ficou mais claro",
        "destaque": "e mais fácil de ler.",
        "categoria": "Novidade",
        "data": "2026-12-21",
        "autor": "Equipe Locus",
        "leitura": 2,
        "resumo": "Fundo claro, títulos maiores e mais respiro entre os blocos. O tema escuro continua a um clique.",
        "corpo": [
            ("p", "O Locus Hub ganhou um visual novo. O fundo agora é claro, os títulos ficaram maiores e cada bloco tem mais espaço em volta, para você bater o olho e achar o que procura."),
            ("h", "O que mudou"),
            ("lista", [
                "Tema claro como padrão, com as cores da Locus nos destaques.",
                "Títulos com uma letra de revista, para separar bem cada tela.",
                "Botões e filtros arredondados, mais fáceis de acertar no celular.",
                "Esta área de Notícias, com as novidades do Hub e orientações da equipe.",
            ]),
            ("h", "Prefere o escuro?"),
            ("p", "No canto de cima da tela há um botão com um sol ou uma lua. Um clique troca entre o tema claro e o escuro, e o Hub lembra da sua escolha neste aparelho."),
        ],
    },
    {
        "slug": "vendas-ifood",
        "titulo": "Vendas no iFood,",
        "destaque": "loja por loja.",
        "categoria": "Vendas",
        "data": "2026-12-21",
        "autor": "Equipe Locus",
        "leitura": 3,
        "resumo": "A tela de Vendas mostra pedidos, faturamento e cancelamentos de cada loja direto do iFood, no período que você escolher.",
        "corpo": [
            ("p", "A tela Vendas no iFood busca os números de cada loja direto na fonte. Você escolhe a loja e o período e vê pedidos, faturamento, ticket médio e cancelamentos, além de como as vendas se dividem por forma de pagamento e tipo de entrega."),
            ("h", "Para que serve"),
            ("p", "É o lugar para conferir um número antes de falar com o lojista. Se ele disser que a semana foi fraca, você abre a loja, escolhe os mesmos dias e conversa em cima do mesmo dado que ele vê no Portal do Parceiro."),
            ("h", "Ainda em homologação"),
            ("p", "Enquanto o iFood não conclui a homologação, as lojas reais aparecem aos poucos. As lojas de demonstração continuam marcadas com o selo Demonstração no topo da tela."),
        ],
    },
    {
        "slug": "campanhas-isca",
        "titulo": "Produto isca",
        "destaque": "que pausa sozinho.",
        "categoria": "Campanhas",
        "data": "2026-12-17",
        "autor": "Equipe Locus",
        "leitura": 3,
        "resumo": "Escreva a campanha do seu jeito, defina o limite de vendas e o Hub pausa o item quando o limite chegar.",
        "corpo": [
            ("p", "Produto isca é aquele item com preço chamativo que traz o cliente para a loja. O risco é vender além da conta e virar prejuízo. Em Campanhas isca você define um limite e o Hub cuida do resto."),
            ("h", "Como pedir"),
            ("p", "Escreva como falaria com um colega, por exemplo: \"X-burguer por R$ 9,90 na Hamburgueria do Centro, até 40 vendas\". O Hub mostra como entendeu o pedido e só começa depois que você confirmar."),
            ("h", "O que acontece no limite"),
            ("p", "Quando as vendas chegam ao limite, o item é pausado e um aviso aparece para você. Reativar é um clique, com um limite novo se quiser continuar."),
        ],
    },
    {
        "slug": "pedidos-whatsapp",
        "titulo": "Pedidos do lojista pelo WhatsApp,",
        "destaque": "com a sua aprovação.",
        "categoria": "Atendimento",
        "data": "2026-12-17",
        "autor": "Equipe Locus",
        "leitura": 3,
        "resumo": "O lojista pede a mudança no grupo, o Hub entende o pedido e nada vai para o cardápio sem o gestor aprovar.",
        "corpo": [
            ("p", "Boa parte do trabalho chega pelo grupo de WhatsApp da loja: pausar um item que acabou, subir um preço, trocar uma descrição. A tela Pedidos do WhatsApp reúne essas mensagens e transforma cada uma numa lista de ações."),
            ("h", "Você sempre confere antes"),
            ("p", "Cada pedido mostra a mensagem original do lojista e o que o Hub pretende fazer. Você pode desmarcar uma ação, corrigir um valor ou recusar o pedido inteiro. Só depois da sua aprovação a mudança é enviada."),
            ("h", "O lojista fica sabendo"),
            ("p", "Ao aprovar, o Hub prepara a resposta para o grupo dizendo o que foi feito. Assim o lojista não precisa perguntar de novo."),
        ],
    },
    {
        "slug": "fila-de-trabalho",
        "titulo": "Fila de trabalho:",
        "destaque": "qual loja precisa de você agora.",
        "categoria": "Dia a dia",
        "data": "2026-12-17",
        "autor": "Equipe Locus",
        "leitura": 2,
        "resumo": "As lojas vêm em ordem de urgência, com o motivo e o próximo passo. Assuma a loja para a equipe saber que ela está com você.",
        "corpo": [
            ("p", "A Fila de trabalho coloca as lojas em ordem, da mais urgente para a menos, e diz o motivo: queda de vendas fora do normal, cancelamento alto, nota baixa ou loja fechada em horário de pico."),
            ("h", "Assumir, anotar, concluir"),
            ("lista", [
                "Assumir avisa a equipe que a loja está com você e tira ela da lista A fazer.",
                "Anotar registra o que foi combinado com o lojista.",
                "Concluir encerra o atendimento e guarda o histórico na página da loja.",
            ]),
            ("p", "No Início você vê as cinco primeiras da fila e o que já está em andamento."),
        ],
    },
    {
        "slug": "mapa-das-lojas",
        "titulo": "Todas as lojas",
        "destaque": "num só mapa.",
        "categoria": "Lojas",
        "data": "2026-12-17",
        "autor": "Equipe Locus",
        "leitura": 2,
        "resumo": "Cada ponto é uma loja. A cor mostra a situação e o tamanho mostra o faturamento ou os pedidos.",
        "corpo": [
            ("p", "O Mapa mostra a carteira inteira de uma vez. Cada ponto é uma loja: vermelho para crítica, amarelo para atenção e verde para tudo certo. O tamanho do ponto pode seguir o faturamento ou o número de pedidos."),
            ("h", "Filtre e abra"),
            ("p", "Dá para filtrar por estado, por tipo de loja e por situação, ou buscar pelo nome. Clique num ponto para ver os números do período e abrir a página da loja."),
        ],
    },
]


def _resumo(n: dict) -> dict:
    return {k: n[k] for k in ("slug", "titulo", "destaque", "categoria", "data", "autor", "leitura", "resumo")} | {"capa": f"/static/assets/noticias/{n['slug']}.jpg"}


def listar() -> list[dict]:
    return [_resumo(n) for n in sorted(NOTICIAS, key=lambda n: n["data"], reverse=True)]


def obter(slug: str) -> dict | None:
    for n in NOTICIAS:
        if n["slug"] == slug:
            return _resumo(n) | {"corpo": [{"tipo": t, "conteudo": c} for t, c in n["corpo"]]}
    return None
