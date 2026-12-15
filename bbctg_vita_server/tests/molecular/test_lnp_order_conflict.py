from unittest.mock import Mock, patch

import pytest

from core.errors import ConflictError
from modules.molecular_cell.lnp import order_service
from modules.molecular_cell.lnp.order_routes import SaveRequest


def test_order_conflict_checks_locked_value_before_writing():
    data = SaveRequest(id=8, gap_note="本地修改", _expected={"gap_note": "旧值"})
    db, row = Mock(), Mock()
    row.to_dict.return_value = {"id": 8, "gap_note": "已被修改"}
    with patch.object(order_service, "load_order", return_value=row) as load:
        with pytest.raises(ConflictError):
            order_service.save(db, data.model_dump(exclude_unset=True))
    load.assert_called_once_with(db, 8, lock=True)
    db.commit.assert_not_called()
