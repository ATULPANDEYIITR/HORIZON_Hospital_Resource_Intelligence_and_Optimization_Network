#include <algorithm>
#include <iostream>
#include <stdexcept>
#include <string>
#include <vector>

struct Stock {
    std::string hospital;
    int quantity;
    int reserved;
    int minimum_reserve;
};

struct Demand {
    std::string destination;
    int quantity;
    int priority;
};

struct Transfer {
    std::string source;
    std::string destination;
    int quantity;
};

struct PlanningResult {
    std::vector<Transfer> transfers;
    int unfilled_quantity = 0;
};

PlanningResult build_plan(std::vector<Stock> stock, std::vector<Demand> demands) {
    for (const auto& item : stock) {
        if (item.quantity < 0 || item.reserved < 0 || item.minimum_reserve < 0 ||
            item.reserved + item.minimum_reserve > item.quantity) {
            throw std::invalid_argument("Invalid inventory or reserve values.");
        }
    }
    for (const auto& demand : demands) {
        if (demand.quantity <= 0 || demand.priority < 1 || demand.priority > 5) {
            throw std::invalid_argument("Invalid demand quantity or priority.");
        }
    }
    std::sort(demands.begin(), demands.end(), [](const Demand& left, const Demand& right) {
        if (left.priority != right.priority) return left.priority > right.priority;
        if (left.destination != right.destination) return left.destination < right.destination;
        return left.quantity < right.quantity;
    });
    std::vector<int> available;
    available.reserve(stock.size());
    for (const auto& item : stock) {
        available.push_back(item.quantity - item.reserved - item.minimum_reserve);
    }
    PlanningResult result;
    for (const auto& demand : demands) {
        int remaining = demand.quantity;
        std::vector<std::size_t> donors;
        for (std::size_t index = 0; index < stock.size(); ++index) {
            if (stock[index].hospital != demand.destination && available[index] > 0) {
                donors.push_back(index);
            }
        }
        std::sort(donors.begin(), donors.end(), [&](std::size_t left, std::size_t right) {
            if (available[left] != available[right]) return available[left] > available[right];
            return stock[left].hospital < stock[right].hospital;
        });
        for (const auto index : donors) {
            const int moved = std::min(remaining, available[index]);
            if (moved <= 0) continue;
            result.transfers.push_back({stock[index].hospital, demand.destination, moved});
            available[index] -= moved;
            remaining -= moved;
            if (remaining == 0) break;
        }
        result.unfilled_quantity += remaining;
    }
    return result;
}

int main() {
    const std::vector<Stock> stock = {
        {"NORTH", 12, 1, 1},
        {"SOUTH", 8, 1, 1},
        {"CENTRAL", 40, 0, 0},
    };
    const std::vector<Demand> demands = {
        {"CENTRAL", 12, 5},
        {"CENTRAL", 5, 2},
    };
    const auto result = build_plan(stock, demands);
    int transferred = 0;
    std::cout << "HORIZON C++17 resource planning demo (dry-run)\n";
    for (const auto& transfer : result.transfers) {
        std::cout << transfer.source << " -> " << transfer.destination
                  << ": " << transfer.quantity << " units\n";
        transferred += transfer.quantity;
    }
    std::cout << "Transferred: " << transferred << " units\n";
    std::cout << "Unfilled: " << result.unfilled_quantity << " units\n";
    if (transferred != 16 || result.unfilled_quantity != 1 || result.transfers.size() != 3) {
        std::cerr << "C++ planner smoke test failed.\n";
        return 1;
    }
    return 0;
}
