# NebulaVendas

Aplicação local de estoque em português. Requer Python 3.10 ou superior com SQLite. Para habilitar as exportações em outra instalação, execute `python -m pip install --target .report-libs -r requirements.txt`.

## Abrir

No Windows, execute `iniciar.cmd` e abra <http://127.0.0.1:8876>. Também é possível iniciar com `python app.py`. Mantenha o terminal aberto durante o uso. No primeiro acesso, escolha seu nome e senha de super admin. O servidor aceita conexões apenas neste computador.

## Experimentar o fluxo

1. Em **Administração → Usuários**, crie um segundo usuário e marque as permissões de conferir quantidades, definir destinos e concluir lotes. O primeiro usuário não pode conferir o próprio lote.
2. Em **Fornecedores**, cadastre o fornecedor. Expanda o fornecedor para criar o grupo e expanda o grupo para adicionar o código de valor. Deixe o código de barras vazio para gerar um identificador interno ou informe o código existente.
3. No **Banco de referências**, cadastre uma referência UN ou GRD e expanda para adicionar suas cores. Para GRD, selecione o tamanho cadastrado em **Estoque → Auxiliares**. Nesse menu também é possível cadastrar destinos. O preço da cor em branco herda o preço geral. A importação aceita CSV UTF-8 exportado de uma planilha. O modelo pode ser baixado na própria tela.
4. Em **Lançamentos**, abra um lote, pesquise uma variação e inclua a quantidade. Envie para conferência com sua senha.
5. Entre como conferente, abra o lote, expanda a referência e selecione o destino de cada unidade. Aceite as quantidades para seguir à separação, onde ainda é possível revisar os destinos. Depois de salvar todos os destinos, avance ao fechamento, escolha o código de valor do fornecedor para cada peça e clique em **Concluir** e confirme a conferência com sua senha. Na **Revisão**, o criador do lote ou um aprovador autorizado compara o detalhamento com o relatório de inclusão e aprova a entrada com a própria senha.
6. Em **Produtos**, expanda a referência até a unidade para consultar o lote e o valor. O saldo considera peças de lotes concluídos destinadas ao estoque e entradas diretas do super admin.

## Relatórios

Em **Relatórios → Gerar relatórios**, abra o relatório de lançamentos, ajuste os filtros e selecione **Gerar e visualizar**. As datas se referem à abertura do lote. O filtro de destino seleciona peças individualmente. Na prévia, baixe a planilha Excel ou o PDF. Ambos reproduzem os dados da geração, inclusive o dashboard quando selecionado e autorizado. Em **Criar relatórios**, salve uma configuração nomeada para reutilização pela equipe. As permissões do módulo ficam em **Administração → Usuários**.

## Dados e verificação

O banco `aurora.sqlite3` fica ao lado de `app.py`. Para copiar uma base local para backup, encerre o aplicativo antes e copie o arquivo e quaisquer arquivos auxiliares `aurora.sqlite3-*` presentes. A variável `AURORA_DB` permite usar outro caminho.

Execute `python -m unittest -v` para verificar o fluxo em uma base temporária.

## Polaris

O botão ao lado de Chat aparece para o super admin e para as contas com a marcação **Polaris → Visualizar tela**. A agente interpreta mensagens localmente com Qwen3-0.6B e llama.cpp. Cada proposta de execução vale dez minutos e pertence à sessão que a solicitou. O sistema reavalia as permissões ao confirmar e registra as ações no log.

Nesta instalação o modelo fica em `.polaris/qwen.gguf` e o executável em `.polaris/runtime/llama-server.exe`, junto às DLLs do pacote CPU x64. Para reinstalar em outra máquina Windows x64, use o pacote oficial [llama.cpp b12833](https://github.com/ggml-org/llama.cpp/releases/tag/b12833) e o arquivo [Qwen3-0.6B-Q8_0.gguf](https://huggingface.co/Qwen/Qwen3-0.6B-GGUF/tree/main), renomeando o modelo para `qwen.gguf`. O servidor de inferência inicia sob demanda, em endereço de loopback, com uma chave temporária.
