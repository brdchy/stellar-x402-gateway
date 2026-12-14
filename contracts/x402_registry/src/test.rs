use super::*;
use soroban_sdk::{testutils::Address as _, Address, Env, String};

#[test]
fn test_initialize_and_prevent_reinit() {
    let env = Env::default();
    env.mock_all_auths();

    let contract_id = env.register(X402Registry, ());
    let client = X402RegistryClient::new(&env, &contract_id);

    let admin = Address::generate(&env);
    client.initialize(&admin);
    assert_eq!(client.get_admin(), admin);

    let second = client.try_initialize(&admin);
    assert_eq!(second, Err(Ok(RegistryError::AlreadyInitialized)));
}

#[test]
fn test_register_provider_and_record_receipt_with_budget() {
    let env = Env::default();
    env.mock_all_auths();

    let contract_id = env.register(X402Registry, ());
    let client = X402RegistryClient::new(&env, &contract_id);

    let admin = Address::generate(&env);
    let provider_owner = Address::generate(&env);
    let payout = Address::generate(&env);
    let asset = Address::generate(&env);
    let agent_owner = Address::generate(&env);
    let agent = Address::generate(&env);

    client.initialize(&admin);

    let provider_id = String::from_str(&env, "price-feed");
    client.register_provider(&provider_owner, &provider_id, &payout, &asset, &100);

    let stored_provider = client.get_provider(&provider_id).unwrap();
    assert_eq!(stored_provider.price, 100);
    assert_eq!(stored_provider.payout, payout);
    assert!(stored_provider.active);

    client.set_agent_budget(&agent_owner, &agent, &250);
    let budget = client.get_agent_budget(&agent).unwrap();
    assert_eq!(budget.daily_limit, 250);
    assert_eq!(budget.spent_today, 0);

    let nonce_1 = String::from_str(&env, "nonce-001");
    let receipt_1 = client.record_receipt(&agent, &provider_id, &nonce_1, &100);
    assert_eq!(receipt_1.amount, 100);
    assert!(client.is_nonce_used(&nonce_1));

    // Replay with the same nonce must fail
    let replay = client.try_record_receipt(&agent, &provider_id, &nonce_1, &100);
    assert_eq!(replay, Err(Ok(RegistryError::NonceAlreadyUsed)));

    // Second valid payment within daily budget
    let nonce_2 = String::from_str(&env, "nonce-002");
    client.record_receipt(&agent, &provider_id, &nonce_2, &150);
    assert_eq!(client.get_agent_budget(&agent).unwrap().spent_today, 250);

    // Third payment exceeding daily budget (250 + 100 > 250) must fail
    let nonce_3 = String::from_str(&env, "nonce-003");
    let over_budget = client.try_record_receipt(&agent, &provider_id, &nonce_3, &100);
    assert_eq!(over_budget, Err(Ok(RegistryError::BudgetExceeded)));
    assert!(!client.is_nonce_used(&nonce_3));
}

#[test]
fn test_reject_underpayment_and_unknown_provider() {
    let env = Env::default();
    env.mock_all_auths();

    let contract_id = env.register(X402Registry, ());
    let client = X402RegistryClient::new(&env, &contract_id);

    let owner = Address::generate(&env);
    let payout = Address::generate(&env);
    let asset = Address::generate(&env);
    let agent = Address::generate(&env);

    let provider_id = String::from_str(&env, "summarize");
    client.register_provider(&owner, &provider_id, &payout, &asset, &500);

    let underpay = client.try_record_receipt(
        &agent,
        &provider_id,
        &String::from_str(&env, "nonce-low"),
        &100,
    );
    assert_eq!(underpay, Err(Ok(RegistryError::InvalidAmount)));

    let unknown = client.try_record_receipt(
        &agent,
        &String::from_str(&env, "missing-api"),
        &String::from_str(&env, "nonce-missing"),
        &500,
    );
    assert_eq!(unknown, Err(Ok(RegistryError::ProviderNotFound)));
}
