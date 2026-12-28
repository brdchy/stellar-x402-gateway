use super::*;
use soroban_sdk::testutils::{Address as _, EnvTestConfig, Ledger as _};

struct Fixture {
    env: Env,
    id: Address,
    merchant: Address,
    payout: Address,
    agent: Address,
    asset: Address,
    path: String,
    nonce: String,
}

impl Fixture {
    fn new() -> Self {
        let mut env = Env::default();
        env.set_config(EnvTestConfig {
            capture_snapshot_at_drop: false,
        });
        env.mock_all_auths();
        let admin = Address::generate(&env);
        let id = env.register(X402Registry, (&admin,));
        let merchant = Address::generate(&env);
        let payout = Address::generate(&env);
        let agent = Address::generate(&env);
        let asset = env
            .register_stellar_asset_contract_v2(admin.clone())
            .address();
        token::StellarAssetClient::new(&env, &asset).mint(&agent, &200);
        let path = String::from_str(&env, "/api/v1/price-feed");
        let nonce = String::from_str(&env, "0123456789abcdef0123456789abcdef");
        let c = X402RegistryClient::new(&env, &id);
        assert_eq!(c.get_admin(), admin);
        c.set_merchant(&merchant, &payout, &true);
        c.register_provider(&merchant, &path, &payout, &asset, &100);
        Self {
            env,
            id,
            merchant,
            payout,
            agent,
            asset,
            path,
            nonce,
        }
    }

    fn client(&self) -> X402RegistryClient<'_> {
        X402RegistryClient::new(&self.env, &self.id)
    }
    fn budget(&self, n: i128) {
        self.client()
            .set_agent_budget(&self.agent, &self.agent, &self.asset, &n);
    }
    fn spent(&self) -> i128 {
        self.client()
            .get_agent_budget(&self.agent, &self.asset)
            .unwrap()
            .spent_today
    }
    fn pay(&self) -> Result<PaymentReceipt, RegistryError> {
        self.client()
            .try_record_receipt(
                &self.agent,
                &self.path,
                &self.nonce,
                &self.asset,
                &self.payout,
                &100,
                &200_000,
            )
            .map(|r| r.unwrap())
            .map_err(|e| e.unwrap())
    }
}

#[test]
fn transfer_and_verify_exact_receipt_once() {
    let f = Fixture::new();
    let c = f.client();
    let sac = token::TokenClient::new(&f.env, &f.asset);
    f.budget(200);
    let mut r = f.pay().unwrap();
    assert!(c.verify_receipt(&r));
    r.amount += 1;
    assert!(!c.verify_receipt(&r));
    assert_eq!(f.pay(), Err(RegistryError::NonceAlreadyUsed));
    assert_eq!(sac.balance(&f.payout), 100);
    assert_eq!(sac.balance(&f.agent), 100);
    assert_eq!(f.spent(), 100);
}

#[test]
fn budget_required_and_midnight_utc_reset() {
    let mut f = Fixture::new();
    f.env.ledger().set_timestamp(86_390);
    assert_eq!(f.pay(), Err(RegistryError::BudgetNotFound));
    f.budget(100);
    f.pay().unwrap();
    f.nonce = String::from_str(&f.env, "11111111111111111111111111111111");
    f.budget(0);
    f.budget(199);
    assert_eq!(f.spent(), 100);
    assert_eq!(f.pay(), Err(RegistryError::BudgetExceeded));
    assert!(!f.client().is_nonce_used(&f.nonce));
    f.env.ledger().set_timestamp(86_400);
    assert_eq!(f.spent(), 0);
    f.pay().unwrap();
    assert_eq!(f.spent(), 100);
}

#[test]
fn agent_cannot_raise_delegated_limit() {
    let f = Fixture::new();
    let c = f.client();
    c.set_agent_budget(&f.merchant, &f.agent, &f.asset, &10);
    assert_eq!(
        c.try_set_agent_budget(&f.agent, &f.agent, &f.asset, &200),
        Err(Ok(RegistryError::Unauthorized))
    );
    assert_eq!(f.pay(), Err(RegistryError::BudgetExceeded));
}

#[test]
fn revoked_merchant_and_provider_takeover() {
    let f = Fixture::new();
    let c = f.client();
    f.budget(100);
    assert_eq!(
        c.try_register_provider(&f.agent, &f.path, &f.payout, &f.asset, &1),
        Err(Ok(RegistryError::MerchantDenied))
    );
    c.set_merchant(&f.agent, &f.payout, &true);
    assert_eq!(
        c.try_register_provider(&f.agent, &f.path, &f.payout, &f.asset, &1),
        Err(Ok(RegistryError::Unauthorized))
    );
    c.set_merchant(&f.merchant, &f.payout, &false);
    assert_eq!(f.pay(), Err(RegistryError::MerchantDenied));
    assert_eq!(f.spent(), 0);
}

#[test]
fn changed_price_payout_unknown_provider_and_expiry() {
    let mut f = Fixture::new();
    let c = f.client();
    f.budget(500);
    for price in [99, 101] {
        assert_eq!(
            c.try_record_receipt(&f.agent, &f.path, &f.nonce, &f.asset, &f.payout, &price, &10),
            Err(Ok(RegistryError::QuoteChanged))
        );
    }
    assert_eq!(
        c.try_record_receipt(
            &f.agent,
            &f.path,
            &f.nonce,
            &f.asset,
            &f.merchant,
            &100,
            &10
        ),
        Err(Ok(RegistryError::QuoteChanged))
    );
    f.path = String::from_str(&f.env, "unknown");
    assert_eq!(f.pay(), Err(RegistryError::ProviderNotFound));
    f.env.ledger().set_timestamp(200_000);
    assert_eq!(f.pay(), Err(RegistryError::Expired));
    assert_eq!(f.spent(), 0);
}

#[test]
fn transfer_failure_rolls_back() {
    let f = Fixture::new();
    let c = f.client();
    f.budget(500);
    c.register_provider(&f.merchant, &f.path, &f.payout, &f.asset, &300);
    assert!(c
        .try_record_receipt(&f.agent, &f.path, &f.nonce, &f.asset, &f.payout, &300, &10)
        .is_err());
    assert_eq!(f.spent(), 0);
    assert!(!c.is_nonce_used(&f.nonce));
}

#[test]
fn currencies_have_independent_caps() {
    let mut f = Fixture::new();
    f.budget(0);
    let xlm = f.asset.clone();
    f.asset = f
        .env
        .register_stellar_asset_contract_v2(Address::generate(&f.env))
        .address();
    token::StellarAssetClient::new(&f.env, &f.asset).mint(&f.agent, &100);
    let c = f.client();
    c.register_provider(&f.merchant, &f.path, &f.payout, &f.asset, &100);
    assert_eq!(f.pay(), Err(RegistryError::BudgetNotFound));
    f.budget(100);
    f.pay().unwrap();
    assert_eq!(c.get_agent_budget(&f.agent, &xlm).unwrap().spent_today, 0);
    assert_eq!(f.spent(), 100);
}

#[test]
fn admin_auth_enforced() {
    let f = Fixture::new();
    f.env.mock_auths(&[]);
    assert!(f
        .client()
        .try_set_merchant(&f.agent, &f.agent, &true)
        .is_err());
    assert!(f
        .client()
        .try_set_agent_budget(&f.agent, &f.agent, &f.asset, &500)
        .is_err());
}
