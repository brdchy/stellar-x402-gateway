#![no_std]

use soroban_sdk::{
    contract, contracterror, contractevent, contractimpl, contracttype, token, Address, Env, String,
};

#[contracterror]
#[derive(Copy, Clone, Debug, Eq, PartialEq, PartialOrd, Ord)]
#[repr(u32)]
pub enum RegistryError {
    InvalidInput = 1,
    QuoteChanged = 2,
    Unauthorized = 3,
    ProviderNotFound = 4,
    MerchantDenied = 5,
    InvalidAmount = 6,
    BudgetExceeded = 7,
    NonceAlreadyUsed = 8,
    BudgetNotFound = 9,
    Expired = 10,
}

#[contracttype]
enum Key {
    Admin,
    Merchant(Address, Address),
    Provider(String, Address),
    Budget(Address, Address),
    Receipt(String),
}

#[contracttype]
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Provider {
    pub owner: Address,
    pub payout: Address,
    pub asset: Address,
    pub price: i128,
}

#[contracttype]
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct AgentBudget {
    pub owner: Address,
    pub daily_limit: i128,
    pub spent_today: i128,
    pub day: u64,
}

#[contracttype]
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct PaymentReceipt {
    pub nonce: String,
    pub provider_id: String,
    pub agent: Address,
    pub payout: Address,
    pub asset: Address,
    pub amount: i128,
    pub ledger: u32,
    pub paid_at: u64,
    pub spent_today: i128,
    pub daily_limit: i128,
}

#[contractevent]
pub struct Paid {
    #[topic]
    pub agent: Address,
    #[topic]
    pub provider_id: String,
    pub nonce: String,
    pub asset: Address,
    pub amount: i128,
}

#[contract]
pub struct X402Registry;

fn day(env: &Env) -> u64 {
    env.ledger().timestamp() / 86_400
}

#[contractimpl]
impl X402Registry {
    pub fn __constructor(env: Env, admin: Address) {
        env.storage().instance().set(&Key::Admin, &admin);
    }

    pub fn get_admin(env: Env) -> Address {
        env.storage().instance().get(&Key::Admin).unwrap()
    }

    /// Only this merchant and payout pair may be used, even after registration.
    pub fn set_merchant(env: Env, merchant: Address, payout: Address, allowed: bool) {
        Self::get_admin(env.clone()).require_auth();
        let key = Key::Merchant(merchant, payout);
        if allowed {
            env.storage().persistent().set(&key, &true);
        } else {
            env.storage().persistent().remove(&key);
        }
    }

    pub fn is_allowed(env: Env, merchant: Address, payout: Address) -> bool {
        env.storage()
            .persistent()
            .has(&Key::Merchant(merchant, payout))
    }

    pub fn register_provider(
        env: Env,
        owner: Address,
        provider_id: String,
        payout: Address,
        asset: Address,
        price: i128,
    ) -> Result<(), RegistryError> {
        owner.require_auth();
        if price <= 0 {
            return Err(RegistryError::InvalidAmount);
        }
        if provider_id.is_empty() || provider_id.len() > 128 {
            return Err(RegistryError::InvalidInput);
        }
        if !Self::is_allowed(env.clone(), owner.clone(), payout.clone()) {
            return Err(RegistryError::MerchantDenied);
        }
        let key = Key::Provider(provider_id, asset.clone());
        let store = env.storage().persistent();
        if let Some(existing) = store.get::<_, Provider>(&key) {
            if existing.owner != owner {
                return Err(RegistryError::Unauthorized);
            }
        }
        store.set(
            &key,
            &Provider {
                owner,
                payout,
                asset,
                price,
            },
        );
        Ok(())
    }

    pub fn get_provider(env: Env, provider_id: String, asset: Address) -> Option<Provider> {
        env.storage()
            .persistent()
            .get(&Key::Provider(provider_id, asset))
    }

    /// Joint enrollment prevents squatting. Only the original owner can change a cap.
    /// Setting a zero cap pauses the session without resetting its spending history.
    pub fn set_agent_budget(
        env: Env,
        owner: Address,
        agent: Address,
        asset: Address,
        daily_limit: i128,
    ) -> Result<(), RegistryError> {
        owner.require_auth();
        if daily_limit < 0 {
            return Err(RegistryError::InvalidAmount);
        }
        let prior = Self::get_agent_budget(env.clone(), agent.clone(), asset.clone());
        let spent_today = if let Some(budget) = prior {
            if budget.owner != owner {
                return Err(RegistryError::Unauthorized);
            }
            budget.spent_today
        } else {
            if agent != owner {
                agent.require_auth();
            }
            0
        };
        env.storage().persistent().set(
            &Key::Budget(agent, asset),
            &AgentBudget {
                owner,
                daily_limit,
                spent_today,
                day: day(&env),
            },
        );
        Ok(())
    }

    pub fn get_agent_budget(env: Env, agent: Address, asset: Address) -> Option<AgentBudget> {
        let mut budget: AgentBudget = env.storage().persistent().get(&Key::Budget(agent, asset))?;
        let today = day(&env);
        if budget.day != today {
            budget.spent_today = 0;
            budget.day = today;
        }
        Some(budget)
    }

    /// The signed invocation binds the quote. A failed transfer rolls back all writes.
    #[allow(clippy::too_many_arguments)]
    pub fn record_receipt(
        env: Env,
        agent: Address,
        provider_id: String,
        nonce: String,
        asset: Address,
        payout: Address,
        amount: i128,
        expires_at: u64,
    ) -> Result<PaymentReceipt, RegistryError> {
        agent.require_auth();
        let now = env.ledger().timestamp();
        if now >= expires_at {
            return Err(RegistryError::Expired);
        }
        if nonce.len() != 32 || payout == agent {
            return Err(RegistryError::InvalidInput);
        }
        let store = env.storage().persistent();
        let receipt_key = Key::Receipt(nonce.clone());
        if store.has(&receipt_key) {
            return Err(RegistryError::NonceAlreadyUsed);
        }
        let provider = Self::get_provider(env.clone(), provider_id.clone(), asset.clone())
            .ok_or(RegistryError::ProviderNotFound)?;
        if payout != provider.payout || amount != provider.price {
            return Err(RegistryError::QuoteChanged);
        }
        if !Self::is_allowed(env.clone(), provider.owner, payout.clone()) {
            return Err(RegistryError::MerchantDenied);
        }
        let mut budget = Self::get_agent_budget(env.clone(), agent.clone(), asset.clone())
            .ok_or(RegistryError::BudgetNotFound)?;
        budget.spent_today = budget
            .spent_today
            .checked_add(amount)
            .filter(|&n| n <= budget.daily_limit)
            .ok_or(RegistryError::BudgetExceeded)?;
        store.set(&Key::Budget(agent.clone(), asset.clone()), &budget);

        token::TokenClient::new(&env, &asset).transfer(&agent, &payout, &amount);
        let receipt = PaymentReceipt {
            nonce: nonce.clone(),
            provider_id: provider_id.clone(),
            agent: agent.clone(),
            asset: asset.clone(),
            payout,
            amount,
            paid_at: now,
            ledger: env.ledger().sequence(),
            daily_limit: budget.daily_limit,
            spent_today: budget.spent_today,
        };
        store.set(&receipt_key, &receipt);
        Paid {
            agent,
            provider_id,
            nonce,
            asset,
            amount,
        }
        .publish(&env);
        Ok(receipt)
    }

    pub fn is_nonce_used(env: Env, nonce: String) -> bool {
        env.storage().persistent().has(&Key::Receipt(nonce))
    }

    pub fn get_receipt(env: Env, nonce: String) -> Option<PaymentReceipt> {
        env.storage().persistent().get(&Key::Receipt(nonce))
    }

    pub fn verify_receipt(env: Env, receipt: PaymentReceipt) -> bool {
        Self::get_receipt(env, receipt.nonce.clone()) == Some(receipt)
    }
}

#[cfg(test)]
mod test;
