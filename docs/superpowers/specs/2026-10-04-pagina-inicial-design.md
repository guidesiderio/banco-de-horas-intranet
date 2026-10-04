# Página inicial para divulgação

Data: 2026-10-04
Situação: aprovado em conversa, aguardando revisão do texto

## Objetivo

Dar ao serviço uma página inicial que possa ser divulgada em grupos de WhatsApp de estagiários do TJ-PI. Hoje quem abre `banco-de-horas-plum.vercel.app` sem sessão cai direto no formulário de usuário e senha, seguido do painel "Aviso". A página não tem descrição nem imagem para a prévia do link (só o `<title>` "Banco de Horas Real") e usa um ícone vazio (`<link rel="icon" href="data:,">`).

A entrega está pronta quando:

- o link colado no WhatsApp gera um cartão com título, descrição e imagem;
- quem abre no celular entende o problema (o limite de 5h por dia) na primeira tela, sem rolar;
- a pessoa consegue ver um painel de exemplo antes de dar a senha;
- a pessoa chega ao formulário de entrada a partir da abertura ou do exemplo.

## Decisões tomadas

| Tema | Decisão |
|---|---|
| Canal de divulgação | Grupos de WhatsApp; a página é pensada primeiro para celular |
| Argumento | Explicação do limite de 5h e um painel de exemplo com dados fictícios |
| Onde fica a página | No próprio `dashboard/index.html`, no estado sem sessão; sem rotas novas na API |
| Painel de exemplo | O painel real, desenhado por `render()` a partir de `dashboard/exemplo.json` |
| Formulário e "Aviso" | Continuam como estão, depois da apresentação |
| Tema | Mantém o "Tech Neobrutalism" descrito no `CLAUDE.md` |

Abordagens descartadas: uma página separada (`inicio.html` em `/`, painel em `/painel`), que mexeria no roteamento, no redirecionamento de quem tem sessão e no modo local sem ganho para quem recebe o link; e capturas de tela estáticas do painel, que envelhecem a cada mudança no painel e não são interativas.

## Tela inicial

Vale para quem abre o site sem sessão (classe `sem-sessao` no `body`). O modo local não muda, porque `/api/dados` sempre responde com dados e o painel abre direto. As seções seguem o padrão do painel: selo numerado, título e painéis com aba. Ordem, de cima para baixo:

00, abertura (o conteúdo da primeira tela do celular):

- Título: "A intranet conta no máximo 5h por dia. Este painel soma o resto."
- Texto: "Para estagiários do TJ-PI. Você entra com o mesmo usuário e senha da intranet, o serviço lê seu Registro Frequência e recalcula o saldo do banco de horas sem o limite diário."
- Botão "Entrar", que rola até o formulário.
- Botão "Ver um painel de exemplo", que abre o modo de exemplo.

01, como funciona: um painel com um dia de exemplo, com as barras em texto que o painel já usa (hachura para o valor da intranet, mostarda para o que fica de fora):

```
Batidas            08:00  14:30
Tempo trabalhado   6:30   [|||||||||||||]
A intranet conta   5:00   [||||||||||---]
Fica de fora       1:30   [----------|||]
```

Abaixo do dia, a regra: "Saldo real = saldo que a intranet mostra + as horas que ficaram de fora, dia a dia, mês a mês." Por fim: "O serviço só lê a tela de frequência; não registra ponto nem altera nada na intranet."

02, entrar: o formulário (`#formEntrada`) e o painel "Aviso" (`#termos`) atuais, sem mudança de texto, incluindo a nota de que a primeira coleta leva alguns minutos. O painel de acompanhamento da coleta (`#painelColeta`) continua nessa seção.

Rodapé da tela inicial: "Projeto independente, sem vínculo oficial com o TJ-PI."

Enquanto a coleta da primeira entrada roda, a abertura e o "Como funciona" ficam escondidos, como hoje acontece com o formulário e o "Aviso" em `acompanhar()`. Os carimbos da folha continuam "Folha: --" e "Leitura: --" na tela sem sessão.

## Modo de exemplo

### Dados

`scripts/gerar_exemplo.py` monta páginas fictícias no formato que `banco/parser.py` produz, passa por `calculo.consolidar` e grava `dashboard/exemplo.json` (versionado no Git). O JSON acrescenta os campos que o painel lê de `/api/dados`: `usuario: "exemplo"`, `situacao: "ativo"` e um `atualizado_em` fixo.

A função que monta as páginas fica importável pelo teste, que regenera os dados e compara com o arquivo do Git.

Conteúdo fictício: seis meses, de março a agosto de 2026. A maioria dos dias tem 5h; alguns têm de 6h a 7h30; dois dias ficam sem batida de saída; um mês fecha negativo. O resultado deve ter saldo acumulado da intranet negativo e saldo real positivo, na casa de +10h. Como os meses são passados e as datas são fixas, o "hoje" usado em `dias_sem_saida` não altera o resultado.

### Comportamento

- "Ver um painel de exemplo" busca `exemplo.json`, guarda os dados em `DADOS` e mostra o painel com `render()`. Conta, botão Sair e "Excluir minha conta e meus dados" ficam escondidos, e o aviso de senha desatualizada não aparece.
- Uma faixa fixa no topo, mostarda com borda preta, diz "Exemplo com dados fictícios" e tem o botão "Entrar com a minha conta", que volta à tela inicial e rola até o formulário.
- O carimbo "Leitura" mostra "Leitura: exemplo".
- O exemplo usa o endereço `/#exemplo`. Abrir o exemplo empilha uma entrada no histórico, então o botão voltar do celular retorna à tela inicial. Abrir `/#exemplo` direto mostra o exemplo.
- Quem tem sessão e abre `/#exemplo` vê o exemplo. Ao sair dele, `carregar()` roda de novo e mostra o painel da própria pessoa.
- Ao trocar entre exemplo e painel real, o seletor de mês volta para o último mês. Hoje `render()` mantém o índice anterior quando ele existe no novo conjunto, o que mostraria um mês diferente do esperado.
- Se `exemplo.json` não carregar, a tela inicial continua visível e o erro aparece em `#aviso`.

Os gráficos não precisam de mudança: `renderMeses` e `renderDias` já destroem a instância anterior antes de criar outra.

### O que não muda

`banco/web.py`, `banco/servidor.py` e o modo local. `exemplo.json` é servido pelo `StaticFiles` que já serve `dashboard/`. No modo local o arquivo também fica acessível, mas nenhum botão leva até ele.

## Cartão do WhatsApp e ícone

### Tags no `<head>`

- `<meta name="description">` e `og:description`: "A intranet do TJ-PI conta no máximo 5h por dia. Veja seu saldo com as horas que ficaram de fora."
- `og:title`: "Banco de horas real".
- `og:image`: `https://banco-de-horas-plum.vercel.app/cartao.png`, com `og:image:width` (1200), `og:image:height` (630) e `og:image:alt`.
- `og:url`, `og:type` (`website`) e `og:locale` (`pt_BR`).
- `theme-color`: `#f3eedf`, a cor do papel.

O endereço de produção fica escrito no HTML porque a imagem precisa de URL absoluta. O modo local e os previews apontam para a imagem de produção, o que não afeta nenhum dos dois.

### Imagem do cartão

`dashboard/cartao.png`, 1200×630, gerada a partir de `scripts/cartao.html` por `scripts/gerar_cartao.py`, que abre o HTML com o Playwright e salva a captura. O PNG vai para o Git; o script e o HTML ficam fora do deploy porque `.vercelignore` já exclui `scripts/`.

Conteúdo da imagem, no tema: folha creme quadriculada, moldura, o logo do relógio, o título "A intranet conta no máximo 5h por dia." em letra grande e o mesmo dia de exemplo da tela inicial. O texto fica concentrado no centro, para continuar legível se o WhatsApp recortar a imagem numa miniatura.

Antes de gerar a imagem final, conferir na documentação oficial do WhatsApp (ou, na falta dela, na do protocolo Open Graph e em relatos atuais) os limites de tamanho de arquivo e de dimensões para a prévia grande, e ajustar formato e compressão ao que for encontrado. Os números que costumam circular (menos de 300 kB, por exemplo) não foram confirmados.

### Ícone

- `dashboard/icone.svg`: o relógio do logo sobre um quadrado mostarda com borda preta, no lugar de `data:,`.
- `dashboard/icone-180.png`, como `apple-touch-icon`, gerado por `scripts/gerar_cartao.py` a partir do SVG.

## Testes

Automáticos:

- `tests/test_exemplo.py`: regenera os dados do exemplo e compara com `dashboard/exemplo.json`; confere saldo acumulado da intranet negativo, saldo real positivo, pelo menos dois dias sem saída e pelo menos um mês com saldo real negativo.
- `tests/test_web.py`: `/exemplo.json`, `/cartao.png` e `/icone.svg` respondem 200 sem sessão; o HTML de `/` traz `og:image` com URL absoluta e o link do ícone.
- `tests/test_pagina_inicial.py`: Playwright contra a API com armazenamento em memória (a mesma base de `scripts/dev_web.py`), servida por uvicorn numa thread. Casos:
  - sem sessão, a abertura e o botão "Entrar" aparecem e as seções do painel não;
  - "Ver um painel de exemplo" leva a `#exemplo`, mostra a faixa e um saldo diferente de `--:--:--`, e esconde Sair e "Excluir minha conta e meus dados";
  - voltar no histórico retorna à tela inicial;
  - abrir `/#exemplo` direto mostra o exemplo.

Verificação manual antes de dar a entrega por terminada:

- capturas com o Playwright em 375 px, 360 px e 1280 px de largura, conferindo a abertura na primeira tela do celular, as barras do dia de exemplo e a faixa do exemplo;
- tamanho de `cartao.png` dentro do limite encontrado para o WhatsApp;
- `pytest -q` com a suíte inteira passando.

Depois do deploy, fica com o Guilherme colar o link numa conversa do WhatsApp e conferir o cartão. Se o WhatsApp mostrar uma prévia antiga guardada em cache, um parâmetro no link (`?v=2`) força uma nova leitura.

## Documentação

- `CLAUDE.md`: comandos de `scripts/gerar_exemplo.py` e `scripts/gerar_cartao.py`; a regra de regenerar `exemplo.json` quando mudar o formato da saída de `calculo.consolidar` ou do parser; a página inicial no trecho sobre o dashboard.
- `docs/pendencias.md`: registrar a entrega.

## Fora do escopo

- Calculadora de horas sem login.
- Seção de segurança na apresentação; o "Aviso" junto do formulário continua sendo o lugar dessa informação.
- Domínio próprio, métricas de acesso e página em outro idioma.
