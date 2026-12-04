// Attachments of the new incident form: files can be added one by one, from different folders,
// and each one is shown in its own box. The server checks every file anyway.

const input = document.getElementById("files");
const list = document.getElementById("file-list");
const warning = document.getElementById("file-warning");
const maxFiles = Number(input.dataset.maxFiles);

// All the files chosen so far. The file field forgets the old ones each time, so we keep them here.
const chosen = new DataTransfer();

// Runs every time the user picks something in the file window.
input.addEventListener("change", function () {
  warning.textContent = "";
  for (const file of input.files) {
    if (isAlreadyChosen(file)) {
      continue;
    }
    if (chosen.files.length === maxFiles) {
      warning.textContent = "You can attach at most " + maxFiles + " files.";
      break;
    }
    chosen.items.add(file);
  }
  update();
});

// Tells if the same file is already in the list.
function isAlreadyChosen(newFile) {
  for (const file of chosen.files) {
    if (file.name === newFile.name && file.size === newFile.size && file.lastModified === newFile.lastModified) {
      return true;
    }
  }
  return false;
}

// Puts the chosen files in the field (that is what the form sends) and draws their boxes.
function update() {
  input.files = chosen.files;
  list.textContent = "";
  for (let position = 0; position < chosen.files.length; position++) {
    list.append(createBox(chosen.files[position], position));
  }
}

// The box of one file: its name, its size and a button to remove it.
function createBox(file, position) {
  const box = document.createElement("li");
  box.className = "file-box";

  const name = document.createElement("span");
  // textContent: the name is shown as text, never read as HTML.
  name.textContent = file.name + " (" + sizeText(file.size) + ")";

  const remove = document.createElement("button");
  remove.type = "button";   // so it does not send the form
  remove.className = "file-remove";
  remove.textContent = "Remove";
  remove.addEventListener("click", function () {
    chosen.items.remove(position);
    warning.textContent = "";
    update();
  });

  box.append(name, remove);
  return box;
}

// The size written for people.
function sizeText(bytes) {
  if (bytes < 1024) {
    return bytes + " B";
  }
  if (bytes < 1024 * 1024) {
    return (bytes / 1024).toFixed(1) + " KB";
  }
  return (bytes / (1024 * 1024)).toFixed(1) + " MB";
}
