# Guia de Contribuição — Instances Launcher

Obrigado pelo interesse em colaborar com o **Instances**! Este guia foi feito para ser direto e prático, para que você consiga configurar o ambiente, entender onde mexer no código e enviar sua contribuição em poucos minutos.

---

## 1. Preparando o Ambiente Local

### Pré-requisitos (Ubuntu / Debian / derivados)

```bash
sudo apt update
sudo apt install -y git python3 python3-pip python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 python3-pil
```

### Fork, Clone e Dependências

1. Faça um **Fork** deste repositório no GitHub.
2. Clone o seu fork e instale as dependências Python na pasta local `vendor/`:

```bash
git clone https://github.com/<seu-usuario>/instances-launcher.git
cd instances-launcher
pip3 install --target ./vendor -r requirements.txt
```

3. Teste abrir o app localmente:

```bash
python3 mc_instances.py
```

---

## 2. Mapa Rápido do Código (Onde Mexer)

O projeto foi dividido em módulos pequenos e independentes para facilitar a manutenção:

| Arquivo | Responsabilidade | Quando mexer aqui |
|---|---|---|
| `mc_instances.py` | Interface GTK4 / Libadwaita (cards, diálogos, console, CSS) | Mudanças visuais, novos botões, telas ou atalhos |
| `instance_manager.py` | Criação, edição, ativação, exclusão e migração de instâncias | Regras de pastas, symlinks, `instances.json` |
| `launcher_engine.py` | Detecção de Java, instalação de versões/loaders e `Popen` do jogo | Suporte a loaders, flags JVM, GPU/GameMode, contas |
| `modpack_installer.py` | APIs Modrinth/CurseForge, importação e exportação (`.mrpack`/`.zip`) | Filtros de busca, formatos de import/export |
| `mod_manager.py` | Leitura de `mods.toml` / `fabric.mod.json` e toggle `.jar.disabled` | Metadados de mods, filtros ou ações em lote |
| `build_deb.sh` | Empacotamento Debian (`.deb`) | Alterar versão, dependências de sistema ou ícones |

---

## 3. Fluxo de Trabalho Recomendado

1. **Crie uma branch descritiva** a partir da `main`:
   ```bash
   git checkout -b feat/nome-da-melhoria
   # ou: fix/descricao-do-bug
   ```
2. **Faça alterações pequenas e focadas:** evite misturar várias funcionalidades diferentes no mesmo Pull Request.
3. **Teste antes de commitar:**
   - Verifique a sintaxe de todos os módulos:
     ```bash
     python3 -m py_compile *.py
     ```
   - Rode o app (`python3 mc_instances.py`) e teste o fluxo alterado com um `HOME` isolado quando mexer em criação/migração de instâncias:
     ```bash
     HOME=$(mktemp -d) python3 mc_instances.py
     ```
   - Se alterou o empacotamento, valide a geração do `.deb`:
     ```bash
     ./build_deb.sh
     dpkg-deb -I dist/instances_*.deb
     ```
4. **Padrão de commits (Conventional Commits simples):**
   - `feat: adiciona suporte a login microsoft`
   - `fix: corrige selecao de java para versoes 1.21`
   - `refactor: simplifica filtro de busca no gerenciador de mods`
   - `docs: atualiza instrucoes de instalacao`
5. **Abra o Pull Request** explicando:
   - O que foi feito e por quê;
   - Como testar (passo a passo curto);
   - Print da tela (se houver mudança visual).

---

## 4. Boas Ideias para Contribuir

- Suporte opcional a login com conta Microsoft (OAuth2 via `minecraft-launcher-lib`).
- Download automático de Java 17/21 caso o usuário não tenha instalado no sistema.
- Busca e instalação de mods avulsos (Modrinth) direto dentro do Gerenciador de Mods.
- Clonagem de instância em 1 clique.
- Suíte de testes automatizados (`unittest`) e CI no GitHub Actions para validar o build do `.deb`.

Qualquer dúvida, abra uma **Issue** descrevendo a ideia ou problema antes de começar!
