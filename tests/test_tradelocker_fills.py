"""TradeLockerBroker.closed_trade: rebuild one position from the order history (no network)."""
import pandas as pd

from atlas_trader.brokers.tradelocker import TradeLockerBroker


class _Api:
    def __init__(self, df):
        self.df = df

    def get_all_orders(self, lookback_period, history):
        assert history is True
        return self.df


def _broker(rows):
    b = TradeLockerBroker.__new__(TradeLockerBroker)     # skip the login
    b._last_call = {}
    b.api = _Api(pd.DataFrame(rows))
    return b


def _o(pid, side, qty, px, t, status="Filled", typ="market"):
    return {"positionId": pid, "side": side, "filledQty": qty, "avgPrice": px, "lastModified": t,
            "status": status, "type": typ}


def test_partial_then_stop_is_averaged():
    b = _broker([_o(7, "buy", 0.4, 3700.0, 1), _o(7, "sell", 0.2, 3710.0, 2),
                 _o(7, "sell", 0.2, 3700.0, 3, typ="stop"), _o(7, "sell", 0.2, 0, 4, status="Cancelled"),
                 _o(8, "sell", 1.0, 3650.0, 1)])
    assert b.closed_trade("7") == {"side": 1, "qty": 0.4, "entry": 3700.0, "exit": 3705.0}


def test_open_or_unknown_position_returns_none():
    b = _broker([_o(8, "sell", 1.0, 3650.0, 1), _o(9, "buy", 1.0, 3650.0, 1), _o(9, "sell", 0.5, 3651.0, 2)])
    assert b.closed_trade("8") is None          # no close yet
    assert b.closed_trade("9") is None          # only half closed
    assert b.closed_trade("10") is None         # not in the history
