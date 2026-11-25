# Pharmacy Inventory System

## Requirements
What the system should do
1. User accounts: Allow users to log in and log out. The administrator manages accounts and decides what each role can access.
2. Medicine records: Allow authorized staff to add, edit, view, and search medicines. Save each medicine’s name, category, strength, and minimum stock level.
3. Batch records: Keep each batch separate. Save its batch number, quantity, purchase date, and expiry date.
4. Receive stock: When medicines arrive, create a new batch or add the received quantity to the correct existing batch.
5. Record sales: Save each sale and subtract the quantity sold from the selected batch. Block sales that exceed the available stock.
6. Track expiry: Show which batches are normal, near expiry, or expired. Alert users about near-expiry and expired batches.
7. Suggest which batch to sell first: Recommend the available, non-expired batch with the earliest expiry date. This is called First Expiry, First Out (FEFO).
8. Warn about low stock: Show an alert when usable stock reaches or falls below the medicine’s minimum level.
9. Suggest reorder quantities: Use current usable stock and available sales history to suggest how much to order.
10. Track stock changes: Keep a history of stock received, sold, or adjusted. Record who made the change and when.
11. Show reports: Provide basic reports for current stock, expiry status, and sales.
12. Filter batches: Let users filter batches by expiry status or stock condition.

## Stackholders
Who uses it?

User	             Main job
Administrator	     Manages accounts, permissions, and settings.
Pharmacist	         Checks expiry alerts, follows batch suggestions, and records sales.
Inventory staff	     Adds medicines and batches, receives stock, and checks low-stock alerts.
Manager or owner	 Reviews reports, expiry risks, and reorder suggestions.

Non-Functional Requirements:
These requirements describe how well the Pharmacy Inventory System should work.

1. Ease of use:           Pharmacy staff should be able to use the system with basic computer skills.
2. Speed:                 Common tasks like logging in, searching for medicines, and saving sales should be quick.
3. Reliability:           The system should save transactions correctly and keep stock quantities accurate.
4. Data validation:       The system should check entries before saving and prevent sales that exceed available stock.
5. Security:              The system should protect passwords and give users access according to their roles.
6. Maintenance:           Developers should be able to fix or update one part of the system without reworking the whole application.
7. Portability:           The system should run consistently on supported computers using Docker.
8. Backup and recovery:   The database should have a backup plan so records can be restored after a failure.
9. Room to grow:          The system should support adding more users and features in the future.


## Questions