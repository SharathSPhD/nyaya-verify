using System;
using System.Collections;
using System.Collections.Generic;
using UnityEngine;
using UnityEngine.Networking;

namespace Fintwin
{
    // DTOs mirror the engine API (fintwin-game/engine). Values are strings in the twin CSVs, so most fields are strings.
    [Serializable] public class CountryPin { public string iso2, name, tier; public float lat, lon; public bool hub; public int banks, accounts; }
    [Serializable] public class WorldDto { public CountryPin[] countries; }
    [Serializable] public class CountryInfo { public string iso2, iso3, name, region, income_group, gdp_pc, pop, gini, findex, internet, remit_gdp, trade_gdp, sanction_entries, exposure, tier, hub; }
    [Serializable] public class BankRow { public string bank_id, bic, country, size, screening_quality, iso20022_native, synthetic_test_bic; public int accounts; }
    [Serializable] public class CountryDto { public CountryInfo country; public BankRow[] banks; }
    [Serializable] public class AccountRow { public string account_id, customer_id, bank_id, opened_day, segment, monthly_income, country; }
    [Serializable] public class BankDto { public BankRow bank; public AccountRow[] accounts; }
    [Serializable] public class KycRow { public string customer_id, party_type, country, pep, occupation, source_of_funds, expected_monthly_turnover, channel, high_risk_sector, foreign_ubo, risk_rating, cdd_level; }
    [Serializable] public class TxnRow { public string txn_id, ts, src_account, dst_account, amount, currency, payment_format, label, scheme_id, typology, decoy_type, src_country, dst_country; }
    [Serializable] public class AccountDto { public AccountRow account; public KycRow kyc; public TxnRow[] transactions; }
    [Serializable] public class RailRow { public string txn_id, rail, scheme, currency, instructed_amount, fx_eur_per_unit, charge_bearer, uetr, correspondent_chain; }
    [Serializable] public class MessageRow { public string message_id, type, format, sender_bic, receiver_bic, body; public int hop; }
    [Serializable] public class SchemeRow { public string scheme_id, kind, typology; public string[] red_flags; public int n_txns; public float total_amount; public string start, end; }
    [Serializable] public class TxnDto { public TxnRow txn; public RailRow rail; public MessageRow[] messages; public SchemeRow scheme; }

    // lessons.json (generated from the RegTech knowledge base by fintwin-game/lessons/build_lessons.py)
    [Serializable] public class LessonCard { public string kind, title, text, term, expansion, plain, biz, tech, module, moduleTitle, lesson; public string[] aka; }
    [Serializable] public class CardSet { public string key; public LessonCard[] items; }
    [Serializable] public class LessonsDto { public string source; public string[] kbFiles; public CardSet[] cards; public LessonCard[] glossary; }
    [Serializable] public class CoastLine { public float[] p; }
    [Serializable] public class CoastDto { public CoastLine[] lines; }

    [Serializable] public class FlowRow { public string src, dst; public int n; }
    [Serializable] public class FlowsDto { public FlowRow[] flows; }
    [Serializable] public class RevealDto { public string txn_id, label, typology, decoy_type; public SchemeRow scheme; }

    [Serializable] public class CaseRow { public string account_id, bank_id, country; public int n; }
    [Serializable] public class CasesDto { public CaseRow[] cases; }

    public class FintwinApi : MonoBehaviour
    {
        public string baseUrl = "http://127.0.0.1:8810";

        public IEnumerator Get<T>(string path, Action<T> ok, Action<string> fail)
        {
            using (var req = UnityWebRequest.Get(baseUrl + path))
            {
                req.timeout = 20;
                yield return req.SendWebRequest();
                if (req.result != UnityWebRequest.Result.Success)
                {
                    fail?.Invoke($"{req.error} ({baseUrl}{path}). Is the engine running? cd fintwin-game/engine && PYTHONPATH=. python3 -m fintwin_game.server <release>");
                    yield break;
                }
                T parsed;
                try { parsed = JsonUtility.FromJson<T>(req.downloadHandler.text); }
                catch (Exception e) { fail?.Invoke("bad JSON from " + path + ": " + e.Message); yield break; }
                ok(parsed);
            }
        }
    }
}
