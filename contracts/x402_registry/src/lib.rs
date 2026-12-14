#![no_std]

use soroban_sdk::{contract, contracterror, contractimpl, contracttype, Address, Env, String};

/// Approximate number of Stellar ledgers per 24 hours (~5s per ledger).
const LEDGERS_PER_DAY: u32 = 17_280;

#[contracterror]
#[derive(Copy, Clone, Debug, Eq, PartialEq, PartialOrd, Ord)]
#[repr(u32)]
pub enum RegistryError {
    AlreadyInitialized = 1,
    NotInitialized = 2,
    Unauthorized = 3,
    ProviderNotFound = 4,
    ProviderInactive = 5,
    InvalidAmount = 6,
    BudgetExceeded = 7,
    NonceAlreadyUsed = 8,
    BudgetNotFound = 9,
}

#[contracttype]
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum DataKey {
    Admin,
    Provider(String),
    AgentBudget(Address),
    Receipt(String),
}

#[contracttype]
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Provider {
    pub owner: Address,
    pub payout: Address,
    pub asset: Address,
    pub price: i128,
    pub active: bool,
}

#[contracttype]
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct AgentBudget {
    pub agent: Address,
    pub owner: Address,
    pub daily_limit: i128,
    pub spent_today: i128,
    pub last_reset_ledger: u32,
}

#[contracttype]
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct PaymentReceipt {
    pub nonce: String,
    pub provider_id: String,
    pub agent: Address,
    pub asset: Address,
    pub amount: i128,
    pub ledger: u32,
}

#[contract]
pub struct X402Registry;

#[contractimpl]
impl X402Registry {
    /// Initializes the registry contract with an administrator address.
    pub fn initialize(env: Env, admin: Address) -> Result<(), RegistryError> {
        if env.storage().instance().has(&DataKey::Admin) {
            return Err(RegistryError::AlreadyInitialized);
        }
        admin.require_auth();
        env.storage().instance().set(&DataKey::Admin, &admin);
        Ok(())
    }

    /// Returns the administrator address if the contract is initialized.
    pub fn get_admin(env: Env) -> Result<Address, RegistryError> {
        env.storage()
            .instance()
            .get(&DataKey::Admin)
            .ok_or(RegistryError::NotInitialized)
    }

    /// Registers or updates a paid API provider endpoint in the registry.
    pub fn register_provider(
        env: Env,
        owner: Address,
        provider_id: String,
        payout: Address,
        asset: Address,
        price: i128,
    ) -> Result<(), RegistryError> {
        if price <= 0 {
            return Err(RegistryError::InvalidAmount);
        }
        owner.require_auth();

        let key = DataKey::Provider(provider_id);
        if let Some(existing) = env.storage().persistent().get::<DataKey, Provider>(&key) {
            if existing.owner != owner {
                return Err(RegistryError::Unauthorized);
            }
        }

        let provider = Provider {
            owner,
            payout,
            asset,
            price,
            active: true,
        };
        env.storage().persistent().set(&key, &provider);
        Ok(())
    }

    /// Returns a registered provider by its identifier.
    pub fn get_provider(env: Env, provider_id: String) -> Option<Provider> {
        env.storage()
            .persistent()
            .get(&DataKey::Provider(provider_id))
    }

    /// Sets or updates the daily spending budget for an AI agent.
    pub fn set_agent_budget(
        env: Env,
        owner: Address,
        agent: Address,
        daily_limit: i128,
    ) -> Result<(), RegistryError> {
        if daily_limit <= 0 {
            return Err(RegistryError::InvalidAmount);
        }
        owner.require_auth();

        let key = DataKey::AgentBudget(agent.clone());
        let current_ledger = env.ledger().sequence();
        let spent_today = match env.storage().persistent().get::<DataKey, AgentBudget>(&key) {
            Some(existing) => {
                if existing.owner != owner {
                    return Err(RegistryError::Unauthorized);
                }
                if current_ledger.saturating_sub(existing.last_reset_ledger) >= LEDGERS_PER_DAY {
                    0
                } else {
                    existing.spent_today
                }
            }
            None => 0,
        };

        let budget = AgentBudget {
            agent,
            owner,
            daily_limit,
            spent_today,
            last_reset_ledger: current_ledger,
        };
        env.storage().persistent().set(&key, &budget);
        Ok(())
    }

    /// Returns the configured budget for an AI agent.
    pub fn get_agent_budget(env: Env, agent: Address) -> Option<AgentBudget> {
        env.storage().persistent().get(&DataKey::AgentBudget(agent))
    }

    /// Records and verifies an x402 payment receipt with replay protection and budget enforcement.
    pub fn record_receipt(
        env: Env,
        agent: Address,
        provider_id: String,
        nonce: String,
        amount: i128,
    ) -> Result<PaymentReceipt, RegistryError> {
        if amount <= 0 {
            return Err(RegistryError::InvalidAmount);
        }
        agent.require_auth();

        let receipt_key = DataKey::Receipt(nonce.clone());
        if env.storage().persistent().has(&receipt_key) {
            return Err(RegistryError::NonceAlreadyUsed);
        }

        let provider: Provider = env
            .storage()
            .persistent()
            .get(&DataKey::Provider(provider_id.clone()))
            .ok_or(RegistryError::ProviderNotFound)?;

        if !provider.active {
            return Err(RegistryError::ProviderInactive);
        }
        if amount < provider.price {
            return Err(RegistryError::InvalidAmount);
        }

        let current_ledger = env.ledger().sequence();
        let budget_key = DataKey::AgentBudget(agent.clone());
        if let Some(mut budget) = env
            .storage()
            .persistent()
            .get::<DataKey, AgentBudget>(&budget_key)
        {
            if current_ledger.saturating_sub(budget.last_reset_ledger) >= LEDGERS_PER_DAY {
                budget.spent_today = 0;
                budget.last_reset_ledger = current_ledger;
            }
            let new_spent = budget
                .spent_today
                .checked_add(amount)
                .ok_or(RegistryError::BudgetExceeded)?;
            if new_spent > budget.daily_limit {
                return Err(RegistryError::BudgetExceeded);
            }
            budget.spent_today = new_spent;
            env.storage().persistent().set(&budget_key, &budget);
        }

        let receipt = PaymentReceipt {
            nonce,
            provider_id,
            agent,
            asset: provider.asset,
            amount,
            ledger: current_ledger,
        };
        env.storage().persistent().set(&receipt_key, &receipt);
        Ok(receipt)
    }

    /// Returns true if a payment nonce has already been recorded.
    pub fn is_nonce_used(env: Env, nonce: String) -> bool {
        env.storage().persistent().has(&DataKey::Receipt(nonce))
    }

    /// Returns a stored payment receipt by nonce.
    pub fn get_receipt(env: Env, nonce: String) -> Option<PaymentReceipt> {
        env.storage().persistent().get(&DataKey::Receipt(nonce))
    }
}

#[cfg(test)]
mod test;
