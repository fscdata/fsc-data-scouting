document.addEventListener('DOMContentLoaded', function() {

    // Each event keeps its own picked list, so picks from an earlier event
    // or season don't carry over when a new event becomes active.
    const storageKey = 'pickedTeams_' + document.querySelector('#picked-teams').dataset.eventId;

    function storePickList() {
        const pickedTeams = [
            ...document.querySelectorAll('#picked-teams tr')
        ].filter(row => row.cells[0] && row.cells[0].textContent) // Skip header rows
         .map(row => {
            return {
                team: row.cells[0].textContent.trim()
            };
        });
        localStorage.setItem(storageKey, JSON.stringify(pickedTeams));
    }

    function setupAddButton(btn) {
        btn.addEventListener('click', function() {
            const row = this.closest('tr');
            const pickedTable = document.querySelector('#picked-teams');
            const newRow = document.createElement('tr');
            
            // Copy over data cells (every cell except the last one, which holds the button)
            for(let i = 0; i < row.cells.length - 1; i++) {
                const td = document.createElement('td');
                td.innerHTML = row.cells[i].innerHTML;
                newRow.appendChild(td);
            }

            // Add remove button
            const removeTd = document.createElement('td');
            const removeBtn = document.createElement('button');
            removeBtn.className = 'remove-btn';
            removeBtn.textContent = 'Remove';
            removeBtn.addEventListener('click', removeFromPicked);
            removeTd.appendChild(removeBtn);
            newRow.appendChild(removeTd);
            
            pickedTable.appendChild(newRow);
            row.remove();
            storePickList();
        });
    }

    function removeFromPicked() {
        const row = this.closest('tr');
        const statsTable = document.querySelector('table:not(#picked-teams)');
        const newRow = document.createElement('tr');
        
        // Copy over data cells (every cell except the last one, which holds the button)
        for(let i = 0; i < row.cells.length - 1; i++) {
            const td = document.createElement('td');
            td.innerHTML = row.cells[i].innerHTML;
            newRow.appendChild(td);
        }
        
        // Add Add button
        const addTd = document.createElement('td');
        const addBtn = document.createElement('button');
        addBtn.className = 'add-btn';
        addBtn.textContent = 'Add';
        setupAddButton(addBtn);
        addTd.appendChild(addBtn);
        newRow.appendChild(addTd);
        
        statsTable.appendChild(newRow);
        row.remove();
        storePickList();
    }

    function loadPickList() {
        const pickedTeams = JSON.parse(localStorage.getItem(storageKey) || '[]');
        
        if (pickedTeams.length === 0) return;
        
        pickedTeams.forEach(pickedTeam => {
            // Find the Add button for this team and click it
            const teamNumberToFind = pickedTeam.team.trim();
            const buttons = document.querySelectorAll('table:not(#picked-teams) .add-btn');
            
            buttons.forEach(btn => {
                const row = btn.closest('tr');
                const teamNumber = row.cells[0].textContent.trim();
                
                if (teamNumber === teamNumberToFind) {
                    btn.click(); // Simulate clicking the Add button
                }
            });
        });
    }

    // Attach event listeners to existing buttons first
    document.querySelectorAll('.add-btn').forEach(btn => {
        setupAddButton(btn);
    });
    
    document.querySelectorAll('.remove-btn').forEach(btn => {
        btn.addEventListener('click', removeFromPicked);
    });
    
    // Load picked teams from localStorage after event listeners are ready
    loadPickList();
});

