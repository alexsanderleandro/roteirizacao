-- Validacao ERP — rodada 2 (Fase 2).
--
-- A rodada 1 filtrava colunas por padrao de nome e escondeu o que eu nao sabia
-- procurar. Aqui o dump e completo das tabelas que faltam fechar. So metadados.
--
-- O que ainda esta em aberto:
--   1. Transportadores: qual e a chave primaria e qual coluna tem o NOME/razao
--      social? Hoje so sei que existe PlacaVeiculo (nvarchar 7), que casa com
--      Cargas.PlacaTransportador.
--   2. Empresas: confirmar CodEmpresa / NomeEmpresa / coluna de inativo
--      (erp_connection.list_companies assume 'inativosn').
--   3. NotaSaida: qual coluna guarda o VALOR da nota? (ValorTotal nao existe)
--      E como se liga a SerieNotaFiscal para ler TipoSerie 12/18?
--   4. Cargas: existe alguma coluna de situacao/status, para nao listar carga
--      ja faturada ou cancelada?

SELECT
    c.TABLE_NAME  AS Tabela,
    c.ORDINAL_POSITION AS Pos,
    c.COLUMN_NAME AS Coluna,
    c.DATA_TYPE   AS Tipo,
    c.CHARACTER_MAXIMUM_LENGTH AS Tamanho,
    c.IS_NULLABLE AS Aceita_Nulo
FROM INFORMATION_SCHEMA.COLUMNS c
WHERE c.TABLE_NAME IN ('Transportadores', 'Empresas', 'Cargas')
ORDER BY c.TABLE_NAME, c.ORDINAL_POSITION;


-- Colunas de NotaSaida que possam ser o valor da nota / ligacao com a serie.
SELECT
    c.COLUMN_NAME AS Coluna,
    c.DATA_TYPE   AS Tipo,
    c.CHARACTER_MAXIMUM_LENGTH AS Tamanho
FROM INFORMATION_SCHEMA.COLUMNS c
WHERE c.TABLE_NAME = 'NotaSaida'
  AND (
        c.COLUMN_NAME LIKE '%Valor%'
     OR c.COLUMN_NAME LIKE '%Total%'
     OR c.COLUMN_NAME LIKE '%Serie%'
      )
ORDER BY c.COLUMN_NAME;


-- Chaves primarias das tabelas que o Desktop usa como origem.
SELECT
    tc.TABLE_NAME  AS Tabela,
    kcu.COLUMN_NAME AS Coluna_PK,
    kcu.ORDINAL_POSITION AS Ordem
FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS tc
JOIN INFORMATION_SCHEMA.KEY_COLUMN_USAGE kcu
     ON kcu.CONSTRAINT_NAME = tc.CONSTRAINT_NAME
WHERE tc.CONSTRAINT_TYPE = 'PRIMARY KEY'
  AND tc.TABLE_NAME IN ('NotaSaida', 'Cargas', 'Clientes',
                        'ClientesEnderecosAdicionais', 'Transportadores',
                        'Empresas', 'Usuarios')
ORDER BY tc.TABLE_NAME, kcu.ORDINAL_POSITION;


-- ---------------------------------------------------------------------------
-- Amostra real: uma carga com suas notas, ja com o endereco resolvido pela
-- regra do CodEndereco. E a validacao de ponta a ponta da query do Desktop —
-- se as linhas sairem com endereco preenchido, a logica esta correta.
-- ---------------------------------------------------------------------------
SELECT TOP 20
    n.CodEmpresa, n.CodCarga, n.Numero, n.NomeCliente, n.CodEndereco,
    n.PesoBruto,
    CASE WHEN LTRIM(RTRIM(n.NFeChaveAcesso)) <> '' THEN 'Autorizada' ELSE 'Pendente' END AS StatusNFe,
    COALESCE(ea.Cep, c.Cep)             AS Cep,
    COALESCE(ea.Endereco, c.Endereco)   AS Endereco,
    COALESCE(ea.NumeroEnd, c.NumeroEnd) AS NumeroEnd,
    COALESCE(ea.Bairro, c.Bairro)       AS Bairro,
    COALESCE(ea.Cidade, c.Cidade)       AS Cidade,
    COALESCE(ea.Estado, c.Estado)       AS Estado
FROM NotaSaida n WITH (NOLOCK)
LEFT JOIN Clientes c WITH (NOLOCK)
       ON c.CodCliente = n.CodCliente
      AND n.CodEndereco = 0
LEFT JOIN ClientesEnderecosAdicionais ea WITH (NOLOCK)
       ON ea.CodCliente = n.CodCliente
      AND ea.CodEndereco = n.CodEndereco
      AND n.CodEndereco > 0
WHERE n.Situacao = 'F'
  AND n.CodCarga > 0
ORDER BY n.DataEmissao DESC;
