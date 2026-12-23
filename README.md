# PluginStreaming Kodi Repository

Fonte Kodi **https://pluginstreaming.github.io** para instalar e atualizar NEXORA, FILMOM, PLUGINSTREAMING e PLUGINSTREAMING VIP. A atualização NEXORA não modifica os arquivos dos três addons já existentes.

## Instalação no Kodi 19+

NEXORA é distribuído para Kodi 19+ (Python 3), não Kodi 18/Leia. Adicione `https://pluginstreaming.github.io` no Gestor de Arquivos do Kodi. Em **Addons → Instalar de um arquivo ZIP**, escolha `repository.plugnstreaming.vip-1.1.0.zip`. Depois abra **Instalar do repositório → PLUGINSTREAMING Repository → Addons de vídeo → NEXORA**. Se possui o repositório 1.0.0, atualize para 1.1.0; não é necessário um novo instalador para a atualização NEXORA 0.3.1.

Instalador: `https://pluginstreaming.github.io/zips/repository.plugnstreaming.vip-1.1.0.zip`. Versões antigas permanecem disponíveis.

## Addons incluídos

| Addon | ID | Versão |
|---|---|---|
| NEXORA | `plugin.video.nexora` | `0.3.1` (Kodi 19+) |
| FILMOM | `plugin.video.filmom` | `1.0.34` |
| PLUGINSTREAMING | `plugin.video.pluginstreaming` | `1.1.3+matrix` |
| PLUGINSTREAMING VIP | `plugin.video.plugnstreaming` | `2.2.8` |
| PLUGINSTREAMING Repository | `repository.plugnstreaming.vip` | `1.1.0` |

Os manifestos e pacotes dos três addons existentes permanecem inalterados.

## NEXORA 0.3.1

Correção do callback de conclusão da busca no Kodi 19+, resolução de servidor/catálogo em segundo plano e reutilização do mapa de categorias por tipo para evitar trabalho repetido. A busca mantém páginas de 60 itens e tolerância a maiúsculas/acentos; a consulta fria ainda depende do tamanho e da conexão do catálogo do provedor.

Ao escolher **REPRODUZIR**, o logo e o emblema animado do NEXORA aparecem durante a inicialização do stream. A tela é removida quando o Kodi informa que o áudio/vídeo iniciou; em erro ou timeout, é limpa com um aviso. A arte ganhou mais espaço e filmes/séries apresentam **LER SINOPSE COMPLETA**. O usuário testou e aprovou esta versão no Kodi; o splash ainda pode variar conforme skin, backend e player externo.

O cliente digita somente sua senha NEXORA individual na primeira ativação. O acesso é renovado automaticamente nas próximas aberturas sem salvar a senha. Antes de migrar usuários da versão 0.1.1, o proprietário deve substituir no GitHub privado cada cadastro antigo sem `password_tag` por um registro gerado no painel, com senha individual, mesmo código administrativo e revisão maior. Até concluir a migração, usuários antigos continuam no login da versão antiga; a ativação somente por senha da versão 0.2.0 não aceita cadastro sem tag. Depois da migração, o cliente informa sua nova senha uma vez para obter token de dispositivo. O proprietário pode bloquear/expirar/trocar o cadastro na configuração privada.

Não há formulário de usuário/senha IPTV no Kodi: cada servidor usa a conta compartilhada definida pelo proprietário no GitHub **privado**, em `servers.json`, campo `credentials` com `username` e `password`. O addon recebe a conta somente após autenticação. Sem esses campos, mostra aviso de pendência ao administrador. Nenhum token GitHub ou senha de provedor é incluído neste repositório ou no pacote NEXORA.

API/painel: `https://nexoraapi-z2zgwsfx.manus.space`, com painel restrito ao proprietário. O serviço é sob demanda; a primeira conexão após inatividade pode demorar.

## Validação e limites

Addon: 44 testes automatizados **simulados**, compilação Python e validação de ZIP/manifesto. A versão 0.3.1 também foi testada e aprovada pelo usuário no Kodi. O controle parental usa PIN local com hash e salt; categorias adultas com nomes comuns são detectadas automaticamente e outras podem ser marcadas manualmente. API: 19 testes, TypeScript e build.

A conta compartilhada pode ser extraída por quem controla um aparelho autenticado e tem limites de conexões simultâneas do provedor. Servidores HTTP não cifram o tráfego com o provedor. Bloquear NEXORA não encerra streams já iniciados nem revoga a conta IPTV; cabe ao provedor/administrador trocar/revogar essa conta quando necessário.
