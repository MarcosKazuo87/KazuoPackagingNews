# FlexPack QC News — Agregador de Embalagens Flexíveis (Custo Zero)

## Como ativar em 3 passos (sem Telegram, sem e-mail e zero tokens)
1. Crie um repositório no **GitHub** e envie todos os arquivos desta pasta.
2. Em **Settings → Pages**, selecione a branch `main` e a pasta `/ (root)` para gerar o link do aplicativo.
3. Em **Actions**, ative o workflow `Atualizar Noticias Embalagens Flexiveis` e clique em **Run workflow** para a primeira coleta. Depois ele roda automaticamente **3x ao dia** (07h, 13h e 19h BRT).

## No celular
Abra o link do GitHub Pages no Chrome/Safari e toque em **Adicionar à tela inicial**. Ele funciona como um aplicativo nativo com **Like**, **Ler depois**, categorias e filtro por período (1 dia, 7 dias, 30 dias, 6 meses).

## Limpeza automática
O script `fetch_news.py` remove notícias com mais de 180 dias do arquivo `data/news.json`, mas tudo o que você **Curtir** ou salvar em **Ler depois** permanece salvo no `localStorage` do seu navegador.
