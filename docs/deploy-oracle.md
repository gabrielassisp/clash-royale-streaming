# Deploy na Oracle Cloud (Always Free)

Roda o projeto inteiro 24/7 numa VM ARM gratuita da Oracle: Kafka, Postgres, produtor, consumidor e dashboard.
A VM tem IP público fixo, que é o que a chave da API do Clash Royale exige.

**Limite grátis (2026):** VM `VM.Standard.A1.Flex` com até **2 OCPUs e 12 GB de RAM** no total da conta.
Criar acima disso pode fazer a Oracle desativar e apagar a máquina.

## 1. Criar a conta

1. Cadastre-se em [cloud.oracle.com/free](https://cloud.oracle.com/free). Pede cartão só para verificação.
2. Escolha a **região inicial** com cuidado: a conta grátis só cria recursos nela. `Brazil East (Sao Paulo)` é a mais próxima; se faltar capacidade ARM, `Brazil Southeast (Vinhedo)` é a alternativa.
3. Em **Billing → Budgets**, crie um orçamento de US$ 1 com alerta por e-mail, para saber na hora se algo sair do grátis.

## 2. Criar a VM

1. **Compute → Instances → Create instance**.
2. **Image:** Canonical Ubuntu 22.04 (ou 24.04).
3. **Shape:** *Change shape → Ampere → VM.Standard.A1.Flex*, com **2 OCPUs e 12 GB**. Confira o selo *Always Free-eligible*.
4. **Networking:** deixe criar a VCN padrão e marque **Assign a public IPv4 address**.
5. **SSH keys:** *Generate a key pair for me* e **baixe a chave privada** (sem ela você perde o acesso).
6. **Boot volume:** 50 GB é suficiente (o grátis cobre até 200 GB no total).
7. Clique em **Create**. Se aparecer *Out of capacity*, tente de novo mais tarde ou em outro *availability domain*.

Anote o **IP público** da instância.

> Para o IP não mudar se a VM for recriada, em **Networking → Reserved public IPs** reserve um IP e associe à VM.

## 3. Liberar a porta do dashboard

Só o dashboard (8501) fica público. Kafka UI e Postgres ficam fechados.

1. Na VM: **Primary VNIC → Subnet → Security List → Add Ingress Rules**:
   - Source CIDR: `0.0.0.0/0`
   - Destination port: `8501`
2. O Ubuntu da Oracle também bloqueia no firewall interno. Depois de entrar por SSH (passo 4):

```bash
sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 8501 -j ACCEPT
sudo netfilter-persistent save
```

## 4. Entrar na VM e instalar o Docker

No seu computador (WSL), com a chave baixada:

```bash
chmod 600 ~/chave-oracle.key
ssh -i ~/chave-oracle.key ubuntu@IP_DA_VM
```

Na VM:

```bash
sudo apt update && sudo apt -y upgrade
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker ubuntu
exit   # saia e entre de novo para o grupo docker valer
```

## 5. Criar a chave da API para o IP da VM

Em [developer.clashroyale.com](https://developer.clashroyale.com), crie uma **chave nova** com o **IP público da VM**.
A chave do seu computador não funciona lá.

## 6. Subir o projeto

```bash
git clone https://github.com/gabrielassisp/clash-royale-streaming.git
cd clash-royale-streaming
cp .env.example .env
nano .env        # CR_TOKEN = chave nova; deixe PG_DSN no Postgres local
```

Feche Kafka UI e Postgres para a internet, deixando-os só na própria VM:

```bash
cat > docker-compose.override.yml <<'EOF'
services:
  kafka-ui:
    ports: !override ["127.0.0.1:8080:8080"]
  postgres:
    ports: !override ["127.0.0.1:5433:5432"]
EOF
```

Suba tudo:

```bash
docker compose --profile local up -d --build
docker compose logs -f producer
```

O dashboard fica em `http://IP_DA_VM:8501`.
Para ver o Kafka UI, use um túnel SSH a partir do seu computador:

```bash
ssh -i ~/chave-oracle.key -L 8080:localhost:8080 ubuntu@IP_DA_VM
# e abra http://localhost:8080
```

Todos os serviços têm `restart: unless-stopped`, então voltam sozinhos se a VM reiniciar.

## 7. Manutenção

| Tarefa | Comando |
|---|---|
| Ver se está tudo de pé | `docker compose ps` |
| Logs da coleta | `docker compose logs --tail 50 producer` |
| Atualizar o código | `git pull && docker compose --profile local up -d --build` |
| Espaço em disco | `df -h` e `docker system df` |

O consumidor apaga partidas com mais de `RETENTION_DAYS` dias (padrão 7), então o banco não cresce sem limite.

## Opcional: link com HTTPS

`http://IP:8501` funciona, mas para um link bonito com HTTPS dá para usar um domínio grátis (DuckDNS) com o Caddy
na frente do Streamlit, ou o Cloudflare Tunnel, que publica o dashboard sem abrir porta nenhuma.
